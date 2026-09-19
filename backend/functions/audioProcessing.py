"""Lightweight, dependency-free (numpy only) audio processing.

Honest scope: this is NOT real noise suppression. Genuine noise
suppression -- isolating a voice from background chatter, traffic, a fan
running -- is a hard, dedicated problem that products like Krisp or
Nvidia's RTX Voice solve with trained neural networks, not a function you
bolt on in an afternoon. What's here is more modest and more honest about
what it actually does:

  * auto_gain_boost -- if speech is genuinely just QUIET (soft speaker,
    mic far away), amplify it toward a target level. This is the most
    likely fix for "barely catch anything spoken", since quiet speech
    that never crosses the VAD's silence threshold never even reaches
    Whisper in the first place -- boosting it earlier in the pipeline
    (before the VAD check, not just before transcription) means genuinely
    spoken words have a real chance of being detected as speech at all.
  * high_pass_filter -- removes low-frequency rumble (AC hum, a desk fan,
    handling noise) below a cutoff. Voice energy lives mostly above
    ~100Hz, so this is a real, if modest, signal-to-noise improvement for
    the specific case of low-frequency noise -- it does nothing for
    broadband noise (chatter, static) at the same frequencies as speech.
  * normalize_loudness_windowed -- evens out volume across a WHOLE
    recording after the fact (for the saved history's played-back audio),
    using a smoothed sliding-window gain rather than one single
    whole-clip multiplier, so a recording with both a loud and a quiet
    speaker in it doesn't stay lopsided.
"""

import numpy as np

SAMPLE_RATE = 16_000


def apply_gain(pcm: np.ndarray, gain_db: float) -> np.ndarray:
    """Multiply by a decibel gain, clipping to [-1, 1] to avoid wraparound
    distortion if the boost pushes a sample out of range."""
    if gain_db == 0:
        return pcm
    factor = 10 ** (gain_db / 20)
    return np.clip(pcm * factor, -1.0, 1.0).astype(np.float32)


def auto_gain_boost(
    pcm: np.ndarray,
    target_peak: float = 0.5,
    max_gain_db: float = 20.0,
) -> np.ndarray:
    """Boost quiet audio toward target_peak, capped at max_gain_db.

    The cap matters: without it, near-silent noise (a near-zero peak) would
    compute an enormous gain and get amplified into loud static, since
    dividing target_peak by a tiny number produces a huge multiplier. A
    genuinely silent/empty frame is returned unchanged rather than divided
    by zero.
    """
    peak = float(np.max(np.abs(pcm))) if pcm.size else 0.0
    if peak < 1e-6:
        return pcm  # essentially silent -- nothing to boost, avoid div-by-zero

    needed_gain_db = 20 * np.log10(target_peak / peak)
    gain_db = min(needed_gain_db, max_gain_db)
    if gain_db <= 0:
        return pcm  # already at or above target -- don't attenuate here
    return apply_gain(pcm, gain_db)


def high_pass_filter(pcm: np.ndarray, sample_rate: int = SAMPLE_RATE, cutoff_hz: float = 100.0) -> np.ndarray:
    """Simple single-pole (RC) high-pass filter, removing energy below
    cutoff_hz. Cheap enough to run on every frame in real time -- this is
    the same basic filter design used in countless embedded audio devices,
    not an approximation of something fancier.
    """
    if pcm.size == 0:
        return pcm

    rc = 1.0 / (2 * np.pi * cutoff_hz)
    dt = 1.0 / sample_rate
    alpha = rc / (rc + dt)

    filtered = np.empty_like(pcm)
    prev_in = pcm[0]
    prev_out = pcm[0]
    filtered[0] = prev_out

    # A true IIR filter is inherently sequential (each output depends on
    # the previous one) -- not vectorizable with plain numpy ops, but a
    # 4096-sample frame (the app's actual frame size) is small enough that
    # a Python loop here costs microseconds, not a meaningful bottleneck.
    for i in range(1, pcm.size):
        cur_in = pcm[i]
        prev_out = alpha * (prev_out + cur_in - prev_in)
        filtered[i] = prev_out
        prev_in = cur_in

    return filtered.astype(np.float32)


def normalize_loudness_windowed(
    pcm: np.ndarray,
    sample_rate: int = SAMPLE_RATE,
    window_s: float = 0.25,
    target_rms: float = 0.15,
    max_gain_db: float = 15.0,
    smoothing_radius: int = 1,
) -> np.ndarray:
    """Even out volume across a whole recording using a smoothed sliding
    window, rather than one single gain applied to the entire clip.

    A single whole-clip gain only helps if the ENTIRE recording is
    uniformly too quiet or too loud. It does nothing if one segment (one
    speaker, one moment) is quiet and another is loud within the SAME
    recording -- which is the actual "equal volume throughout" case being
    asked for here. This computes a gain PER WINDOW based on that window's
    own RMS, then lightly smooths the gain curve across windows so it
    doesn't audibly step at each window boundary.

    window_s and smoothing_radius interact: smoothing_radius=1 averages
    each window with its immediate neighbor on each side. If window_s is
    too large relative to how short a real quiet/loud segment can be, that
    averaging blends a short segment's correction together with its
    louder neighbors and cancels most of the effect -- which is exactly
    what happened with an earlier version of this function using
    window_s=0.5 and smoothing_radius=2 (a 2.5-second effective smoothing
    span): a 1-second quiet segment got its correction diluted by the
    surrounding loud windows and ended up barely changed. 0.25s windows
    with radius=1 (a 0.75s effective span) track shorter real segments
    without over-smoothing them away.
    """
    if pcm.size == 0:
        return pcm

    window_samples = max(1, int(window_s * sample_rate))
    n_windows = int(np.ceil(pcm.size / window_samples))

    window_gains_db = np.zeros(n_windows, dtype=np.float64)
    for w in range(n_windows):
        start = w * window_samples
        end = min(start + window_samples, pcm.size)
        segment = pcm[start:end]
        rms = float(np.sqrt(np.mean(np.square(segment)))) if segment.size else 0.0

        if rms < 1e-6:
            window_gains_db[w] = 0.0  # silence: leave it alone, nothing to normalize
            continue

        needed_gain_db = 20 * np.log10(target_rms / rms)
        window_gains_db[w] = float(np.clip(needed_gain_db, -max_gain_db, max_gain_db))

    smoothed_gains_db = _smooth(window_gains_db, radius=smoothing_radius)

    out = np.empty_like(pcm)
    for w in range(n_windows):
        start = w * window_samples
        end = min(start + window_samples, pcm.size)
        out[start:end] = apply_gain(pcm[start:end], smoothed_gains_db[w])

    return out


def _smooth(values: np.ndarray, radius: int) -> np.ndarray:
    """Simple centered moving average over +/- radius neighbors."""
    if values.size <= 1:
        return values
    out = np.empty_like(values)
    for i in range(values.size):
        lo = max(0, i - radius)
        hi = min(values.size, i + radius + 1)
        out[i] = np.mean(values[lo:hi])
    return out
