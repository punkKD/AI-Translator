"""Rolling audio buffer with energy-based voice activity detection.

Two flush behaviours:
  * should_flush() / flush()   -- utterance is DONE (silence detected).
    Resets the buffer for the next utterance.
  * should_interim_flush() / peek() -- utterance is STILL ONGOING but 10s
    have passed. Returns everything spoken so far WITHOUT resetting, so the
    speaker can keep talking and the next interim/final flush re-transcribes
    the whole thing from the start. This is what lets the UI show a growing
    translation that gets replaced every 10s rather than waiting for a pause.

Every incoming frame is gain-boosted and high-pass filtered (see
audioProcessing.py) BEFORE the VAD threshold check, not just before
transcription. This matters: quiet speech that never crosses
SILENCE_RMS_THRESHOLD never even gets buffered or sent to Whisper at all --
boosting it earlier in the pipeline gives genuinely spoken (if soft) words
a real chance of being detected as speech in the first place, rather than
only improving transcription quality on speech that was already loud
enough to be detected.
"""

import numpy as np

from functions.audioProcessing import auto_gain_boost, high_pass_filter

SAMPLE_RATE = 16_000

# Frames below this RMS are treated as silence. Raise it in noisy rooms,
# lower it if quiet speech is being cut off. Checked AFTER the gain boost
# below, so this threshold is being compared against already-boosted
# audio, not the raw mic signal.
SILENCE_RMS_THRESHOLD = 0.012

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

    def _preroll_capacity(self) -> int:
        return int(PREROLL_S * SAMPLE_RATE)

    def add(self, frame: np.ndarray) -> None:
        """Feed one frame of float32 mono audio.

        The frame is processed (gain-boosted, high-pass filtered) BEFORE
        the VAD decision below, not after -- see the module docstring for
        why that ordering specifically matters for quiet speakers.
        """
        frame = high_pass_filter(frame, sample_rate=SAMPLE_RATE)
        frame = auto_gain_boost(frame)

        rms = float(np.sqrt(np.mean(np.square(frame)))) if frame.size else 0.0
        is_voiced = rms >= SILENCE_RMS_THRESHOLD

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
        return np.concatenate(self._speech)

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
        return audio

    def force_flush(self) -> np.ndarray | None:
        """Flush whatever is buffered, e.g. when the client stops recording."""
        if not self._speech:
            return None
        return self.flush()
