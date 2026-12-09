"""Finding speech in noise, and cleaning it up before Whisper hears it.

Two parts, both used by AudioBuffer (live speech in Real-time and Talk):

SpeechDetector -- decides, frame by frame, whether someone is talking. It
runs Silero VAD, the small neural speech detector that ships inside
faster-whisper (already installed, nothing new to download), carrying its
memory from frame to frame. Unlike a loudness threshold it tells a voice
from a fan, traffic, hum or hiss at the same volume, so noise no longer
keeps an utterance "open" until the 30-second cap. A second check keeps
quieter background voices (a busy cafe) from counting as the speaker: a
frame must also be clearly louder than the room's background level.

clean_utterance -- run once on each finished utterance:
  * high-pass below ~80 Hz (rumble, handling noise, wind thumps)
  * notches out mains hum -- 50 Hz or 60 Hz and its harmonics -- when the
    recording actually has it (detected, not assumed)
  * gentle spectral gating: subtracts the steady background noise (fan,
    air-con, hiss) measured from the moments nobody was talking. Kept mild
    on purpose: heavy denoising leaves "watery" artifacts that make
    Whisper worse, not better.
  * evens out the level, so soft or distant speakers reach Whisper at a
    normal loudness (up to +30 dB), with a soft limiter instead of clipping.

numpy only, apart from onnxruntime which faster-whisper already needs.
"""

import threading

import numpy as np

SAMPLE_RATE = 16_000

# ----------------------------------------------------------- detection ----

CHUNK = 512  # Silero's window at 16 kHz (32 ms)
CONTEXT = 64
START_PROB = 0.5  # a frame starts speech above this
KEEP_PROB = 0.3  # ...and keeps it going above this (hysteresis)

_model = None
_model_lock = threading.Lock()


def _silero():
    global _model
    if _model is None:
        with _model_lock:
            if _model is None:
                from faster_whisper.vad import get_vad_model

                _model = get_vad_model()
    return _model


class SpeechDetector:
    """Streaming speech probability, one AudioBuffer frame at a time."""

    # Background level: a low percentile of the last ~10 s of frame levels.
    FLOOR_WINDOW_S = 10.0
    FLOOR_PERCENTILE = 15
    # When the background is itself voices (a cafe), the speaker must be
    # this much louder than it: x1.6 is about 4 dB to start, x1.25 to go on.
    START_OVER_BACKGROUND = 1.6
    KEEP_OVER_BACKGROUND = 1.25

    def __init__(self) -> None:
        self._h = np.zeros((1, 1, 128), dtype=np.float32)
        self._c = np.zeros((1, 1, 128), dtype=np.float32)
        self._context = np.zeros(CONTEXT, dtype=np.float32)
        self._carry = np.zeros(0, dtype=np.float32)
        self.available = True
        self._levels: list[float] = []
        self._level_sizes: list[int] = []
        # How speech-like the background is (0 = fan/hiss, 1 = other voices).
        self.background_voices = 0.0
        self._filter = StreamFilter()

    def probabilities(self, frame: np.ndarray) -> np.ndarray:
        """Speech probability for each 32 ms piece of this frame."""
        audio = np.concatenate([self._carry, frame.astype(np.float32)])
        usable = audio.size - audio.size % CHUNK
        self._carry = audio[usable:]
        if usable == 0:
            return np.zeros(0, dtype=np.float32)
        chunks = audio[:usable].reshape(-1, CHUNK)
        contexts = np.vstack([self._context, chunks[:-1, -CONTEXT:]]) if len(chunks) > 1 else self._context[None, :]
        self._context = chunks[-1, -CONTEXT:].copy()
        batch = np.concatenate([contexts, chunks], axis=1)
        try:
            out, self._h, self._c = _silero().session.run(None, {"input": batch, "h": self._h, "c": self._c})
        except Exception:
            self.available = False
            return np.zeros(0, dtype=np.float32)
        return np.asarray(out, dtype=np.float32).reshape(-1)

    def is_speech(self, frame: np.ndarray, speaking: bool) -> bool:
        frame = self._filter.process(frame)  # without rumble and hum
        probs = self.probabilities(frame)
        level = _rms(frame)
        if not self.available:
            return level >= 0.012  # the old loudness rule, if the model can't load
        if probs.size == 0:
            return speaking

        self._levels.append(level)
        self._level_sizes.append(frame.size)
        while sum(self._level_sizes) > self.FLOOR_WINDOW_S * SAMPLE_RATE and len(self._levels) > 1:
            self._levels.pop(0)
            self._level_sizes.pop(0)
        floor = float(np.percentile(self._levels, self.FLOOR_PERCENTILE))
        prob = float(np.mean(probs))
        if level <= floor * 1.15:
            # A background-level frame: learn what the background sounds like.
            step = 1 - np.exp(-frame.size / SAMPLE_RATE)  # about a 1-second memory
            self.background_voices += step * (prob - self.background_voices)

        threshold = KEEP_PROB if speaking else START_PROB
        voiced = float(np.mean(probs >= threshold)) >= 0.3
        if voiced and self.background_voices > 0.5 and sum(self._level_sizes) >= SAMPLE_RATE:
            need = self.KEEP_OVER_BACKGROUND if speaking else self.START_OVER_BACKGROUND
            voiced = level >= floor * need
        return voiced


def _rms(x: np.ndarray) -> float:
    return float(np.sqrt(np.mean(np.square(x)))) if x.size else 0.0


# ------------------------------------------------------------- cleanup ----

N_FFT = 512
HOP = 128


def _stft(x: np.ndarray) -> np.ndarray:
    win = np.hanning(N_FFT).astype(np.float32)
    pad = np.concatenate([np.zeros(N_FFT, np.float32), x, np.zeros(N_FFT, np.float32)])
    n = 1 + (pad.size - N_FFT) // HOP
    idx = np.arange(N_FFT)[None, :] + HOP * np.arange(n)[:, None]
    return np.fft.rfft(pad[idx] * win, axis=1)


def _istft(spec: np.ndarray, length: int) -> np.ndarray:
    win = np.hanning(N_FFT).astype(np.float32)
    frames = np.fft.irfft(spec, n=N_FFT, axis=1) * win
    total = N_FFT + HOP * (len(frames) - 1)
    out = np.zeros(total, np.float32)
    norm = np.zeros(total, np.float32)
    for i, f in enumerate(frames):
        out[i * HOP: i * HOP + N_FFT] += f
        norm[i * HOP: i * HOP + N_FFT] += win ** 2
    out /= np.maximum(norm, 1e-6)
    return out[N_FFT: N_FFT + length]


def _peak_ratio(freqs: np.ndarray, power: np.ndarray, f: float) -> float:
    band = (freqs > f - 1.5) & (freqs < f + 1.5)
    around = (np.abs(freqs - f) > 4) & (np.abs(freqs - f) < 25)
    if not band.any() or not around.any():
        return 0.0
    return float(power[band].max() / (np.median(power[around]) + 1e-12))


def detect_hum(x: np.ndarray) -> tuple[int | None, list[int]]:
    """(50 or 60, the harmonics that stand out) if the audio has mains
    hum, else (None, [])."""
    if x.size < SAMPLE_RATE // 2:
        return None, []
    power = np.abs(np.fft.rfft(x * np.hanning(x.size))) ** 2
    freqs = np.fft.rfftfreq(x.size, 1 / SAMPLE_RATE)
    scores = {base: np.mean([_peak_ratio(freqs, power, base * h) for h in (1, 2, 3, 4, 5)]) for base in (50, 60)}
    base = max(scores, key=scores.get)
    if scores[base] <= 30:  # no clear comb of peaks: no hum
        return None, []
    harmonics = [h for h in range(1, int(4000 / base) + 1) if _peak_ratio(freqs, power, base * h) > 8]
    return base, harmonics


def _rumble_and_hum_gain(freqs: np.ndarray, base: int | None, harmonics: list[int], width: float) -> np.ndarray:
    gain = np.clip((freqs - 55) / 35, 0, 1)  # 0 below 55 Hz, full above 90 Hz
    for h in harmonics:
        gain[np.abs(freqs - base * h) <= width] *= 0.02
    return gain


def _filter_rumble_and_hum(x: np.ndarray) -> np.ndarray:
    """High-pass at ~80 Hz, and notch mains hum if the clip has it."""
    base, harmonics = detect_hum(x)
    spec = np.fft.rfft(x)
    freqs = np.fft.rfftfreq(x.size, 1 / SAMPLE_RATE)
    width = max(2.0, 2 * (freqs[1] if freqs.size > 1 else 1.0))
    return np.fft.irfft(spec * _rumble_and_hum_gain(freqs, base, harmonics, width), n=x.size).astype(np.float32)


class StreamFilter:
    """The same rumble and hum removal, for a live stream (what the speech
    detector hears). An FIR filter applied by overlap-save; the hum it
    notches is re-measured from the last few seconds every second or so."""

    TAPS = 4096
    REDETECT_SAMPLES = SAMPLE_RATE

    def __init__(self) -> None:
        self._history = np.zeros(self.TAPS - 1, dtype=np.float32)
        self._recent = np.zeros(0, dtype=np.float32)
        self._since_detect = 0
        self._hum = (None, [])
        self._taps = self._design()

    def _design(self) -> np.ndarray:
        freqs = np.fft.rfftfreq(self.TAPS, 1 / SAMPLE_RATE)
        base, harmonics = self._hum
        mask = _rumble_and_hum_gain(freqs, base, harmonics, width=6.0)
        taps = np.fft.fftshift(np.fft.irfft(mask, n=self.TAPS)) * np.hanning(self.TAPS)
        return taps.astype(np.float32)

    def process(self, frame: np.ndarray) -> np.ndarray:
        self._recent = np.concatenate([self._recent, frame])[-3 * SAMPLE_RATE:]
        self._since_detect += frame.size
        if self._since_detect >= self.REDETECT_SAMPLES:
            self._since_detect = 0
            hum = detect_hum(self._recent)
            if hum != self._hum:
                self._hum = hum
                self._taps = self._design()
        x = np.concatenate([self._history, frame.astype(np.float32)])
        self._history = x[-(self.TAPS - 1):]
        n = 1 << int(np.ceil(np.log2(x.size + self.TAPS)))
        y = np.fft.irfft(np.fft.rfft(x, n) * np.fft.rfft(self._taps, n), n)
        return y[self.TAPS - 1: self.TAPS - 1 + frame.size].astype(np.float32)


def _gate(x: np.ndarray, noise_frames: np.ndarray | None) -> np.ndarray:
    """Mild spectral gating against steady background noise."""
    spec = _stft(x)
    mag = np.abs(spec)
    if noise_frames is not None and noise_frames.size >= N_FFT * 2:
        noise = np.mean(np.abs(_stft(noise_frames)), axis=0)
    else:
        # No noise-only audio: the quietest 15% of moments in each band.
        noise = np.percentile(mag, 15, axis=0)
    gain = 1 - 1.5 * noise[None, :] / np.maximum(mag, 1e-9)
    gain = np.clip(gain, 0.18, 1.0)  # never below about -15 dB: no "watery" artifacts
    # Smooth across time and frequency so single bins don't flicker.
    k = np.ones(3) / 3
    gain = np.apply_along_axis(lambda g: np.convolve(g, k, mode="same"), 0, gain)
    gain = np.apply_along_axis(lambda g: np.convolve(g, k, mode="same"), 1, gain)
    return _istft(spec * gain, x.size)


def _level(x: np.ndarray, target_rms: float = 0.08, max_gain_db: float = 30.0) -> np.ndarray:
    """Bring the speech (the loudest parts, not the pauses) to a normal level."""
    win = 512
    n = x.size // win
    if n == 0:
        return x
    frame_rms = np.sqrt(np.mean(np.square(x[: n * win].reshape(n, win)), axis=1))
    active = frame_rms[frame_rms >= np.percentile(frame_rms, 60)]
    speech_rms = float(np.sqrt(np.mean(np.square(active)))) if active.size else 0.0
    if speech_rms < 1e-6:
        return x
    gain = min(target_rms / speech_rms, 10 ** (max_gain_db / 20))
    y = x * gain
    # Soft limiter: loud peaks are rounded off instead of clipped.
    return (np.tanh(y * 1.2) / np.tanh(1.2)).astype(np.float32) if np.max(np.abs(y)) > 0.9 else y.astype(np.float32)


def clean_utterance(audio: np.ndarray, noise: np.ndarray | None = None, denoise: bool = True) -> np.ndarray:
    """Everything above, in order. `noise` is recent audio where nobody was
    talking, used as the noise profile when available."""
    if audio.size < N_FFT * 2:
        return audio
    x = audio.astype(np.float32) - float(np.mean(audio))
    x = _filter_rumble_and_hum(x)
    if denoise:
        nx = _filter_rumble_and_hum(noise.astype(np.float32)) if noise is not None and noise.size >= N_FFT * 2 else None
        x = _gate(x, nx)
    return _level(x)
