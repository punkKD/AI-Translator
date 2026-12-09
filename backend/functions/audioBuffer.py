"""Rolling audio buffer with voice activity detection.

Two flush behaviours:
  * should_flush() / flush()   -- utterance is DONE (silence detected).
    Resets the buffer for the next utterance.
  * should_interim_flush() / peek() -- utterance is STILL ONGOING but 10s
    have passed. Returns everything spoken so far WITHOUT resetting, so the
    speaker can keep talking and the next interim/final flush re-transcribes
    the whole thing from the start. This is what lets the UI show a growing
    translation that gets replaced every 10s rather than waiting for a pause.

Speech vs. silence is decided by SpeechDetector (functions/speechCleanup.py),
a small neural speech detector, on the raw audio. It used to be a loudness
threshold on gain-boosted audio, which in any background noise (a fan,
hum, hiss) never saw a pause: the noise got boosted over the threshold and
every utterance ran to the 30-second cap before anything was translated.

What flush() and peek() return has been cleaned for Whisper
(speechCleanup.clean_utterance): rumble and hum filtered, steady noise
gently reduced, and the level evened out so soft speakers are heard.
"""

import numpy as np

from functions.speechCleanup import SpeechDetector, clean_utterance

SAMPLE_RATE = 16_000

# "full": filters + noise reduction + level. "filters": no noise reduction.
# "none": raw audio to Whisper (for comparison).
CLEANUP = "full"

# Noise-only audio kept as the noise profile for cleaning (seconds).
NOISE_PROFILE_S = 1.5

# How much continuous silence closes an utterance for good.
SILENCE_DURATION_S = 0.7

# Don't bother transcribing anything shorter than this — usually a cough.
MIN_UTTERANCE_S = 0.4

# How often to re-transcribe + re-translate a still-ongoing utterance.
INTERIM_INTERVAL_S = 10.0

# Hard cap so a non-stop speaker still eventually gets a final result.
# Set well above INTERIM_INTERVAL_S so a long sentence gets a few interim
# updates before being force-closed.
MAX_UTTERANCE_S = 30.0

# How much audio to keep before speech onset, so the first word isn't clipped.
PREROLL_S = 0.25


class AudioBuffer:
    """Accumulates PCM frames and reports utterance boundaries."""

    def __init__(self) -> None:
        self._speech: list[np.ndarray] = []
        self._preroll: list[np.ndarray] = []
        self._silence_samples = 0
        self._speech_samples = 0
        # How much of the current utterance has already been sent as an
        # interim update. Used to decide when the next 10s mark is reached.
        self._last_interim_samples = 0
        self.is_speaking = False
        self._detector = SpeechDetector()
        self._noise: list[np.ndarray] = []

    def _preroll_capacity(self) -> int:
        return int(PREROLL_S * SAMPLE_RATE)

    def add(self, frame: np.ndarray) -> None:
        """Feed one frame of float32 mono audio."""
        is_voiced = self._detector.is_speech(frame, self.is_speaking)
        if not is_voiced and not self.is_speaking:
            self._noise.append(frame)
            total = sum(f.size for f in self._noise)
            while total > NOISE_PROFILE_S * SAMPLE_RATE and len(self._noise) > 1:
                total -= self._noise.pop(0).size

        if is_voiced:
            if not self.is_speaking:
                self.is_speaking = True
                self._speech = list(self._preroll)
                self._speech_samples = sum(f.size for f in self._speech)
                self._last_interim_samples = 0
                self._preroll = []

            self._speech.append(frame)
            self._speech_samples += frame.size
            self._silence_samples = 0
        elif self.is_speaking:
            self._speech.append(frame)
            self._speech_samples += frame.size
            self._silence_samples += frame.size
        else:
            self._preroll.append(frame)
            total = sum(f.size for f in self._preroll)
            while total > self._preroll_capacity() and len(self._preroll) > 1:
                total -= self._preroll[0].size
                self._preroll.pop(0)

    def should_flush(self) -> bool:
        """True when the utterance looks FINISHED (silence, or hit the cap)."""
        if not self.is_speaking:
            return False

        duration = self._speech_samples / SAMPLE_RATE
        if duration < MIN_UTTERANCE_S:
            return False
        if duration >= MAX_UTTERANCE_S:
            return True

        return self._silence_samples / SAMPLE_RATE >= SILENCE_DURATION_S

    def should_interim_flush(self) -> bool:
        """True when speech is STILL ONGOING and another 10s has elapsed.

        Only fires while mid-utterance (silence hasn't closed it) and short
        of the hard cap, since should_flush() handles those cases instead.
        """
        if not self.is_speaking:
            return False

        duration = self._speech_samples / SAMPLE_RATE
        if duration >= MAX_UTTERANCE_S:
            return False

        elapsed_since_last = (self._speech_samples - self._last_interim_samples) / SAMPLE_RATE
        return elapsed_since_last >= INTERIM_INTERVAL_S

    def peek(self) -> np.ndarray | None:
        """Return everything spoken so far WITHOUT resetting the buffer.

        The speaker keeps talking; the next flush (interim or final) will
        re-transcribe from the very start of the utterance, which is what
        lets the translation be replaced wholesale rather than appended to.
        """
        if not self._speech:
            return None

        self._last_interim_samples = self._speech_samples
        return self._clean(np.concatenate(self._speech))

    def flush(self) -> np.ndarray | None:
        """Utterance is done. Return it and reset for the next one."""
        if not self._speech:
            return None

        audio = np.concatenate(self._speech)
        self._speech = []
        self._preroll = []
        self._speech_samples = 0
        self._silence_samples = 0
        self._last_interim_samples = 0
        self.is_speaking = False

        if audio.size / SAMPLE_RATE < MIN_UTTERANCE_S:
            return None
        return self._clean(audio)

    def _clean(self, audio: np.ndarray) -> np.ndarray:
        if CLEANUP == "none":
            return audio
        noise = np.concatenate(self._noise) if self._noise else None
        return clean_utterance(audio, noise, denoise=CLEANUP == "full")

    def force_flush(self) -> np.ndarray | None:
        """Flush whatever is buffered, e.g. when the client stops recording."""
        if not self._speech:
            return None
        return self.flush()
