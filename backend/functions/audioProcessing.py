"""Loudness evening-out for saved recordings (numpy only).

normalize_loudness_windowed evens out volume across a WHOLE recording
after the fact (for the saved history's played-back audio), using a
smoothed sliding-window gain rather than one single whole-clip multiplier,
so a recording with both a loud and a quiet speaker in it doesn't stay
lopsided.

Live speech is handled elsewhere: finding speech in noise and cleaning it
up before Whisper is in functions/speechCleanup.py.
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
