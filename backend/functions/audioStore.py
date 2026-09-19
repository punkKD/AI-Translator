"""Persists the raw audio of a realtime session to a WAV file.

Nothing before this feature ever saved audio at all -- realtimeSocket.py
streamed PCM frames to Whisper for transcription and threw them away
immediately after. To let a session be replayed or shared, the FULL
continuous stream (including silence, not just detected speech) is
buffered as it arrives and written to disk once the session ends, so
playback timestamps line up with real elapsed conversation time.

Buffered in memory rather than streamed straight to disk (a change from an
earlier version of this file) specifically so normalize_loudness_windowed
can be applied to the WHOLE recording at finalize() time -- evening out a
loud speaker and a quiet speaker within the same conversation, which isn't
possible to do frame-by-frame as audio streams in, only after the full
recording is available. Memory cost is trivial for realistic session
lengths: 16kHz mono Int16 is exactly 32,000 bytes/second, so even a full
hour of continuous audio is only ~115MB.

Format: plain WAV via Python's built-in `wave` module -- no extra encoding
dependency, universally playable/shareable.
"""

import os
from pathlib import Path

import numpy as np

from functions.audioBuffer import SAMPLE_RATE
from functions.audioProcessing import normalize_loudness_windowed

AUDIO_DIR = Path(os.getenv("REALTIME_AUDIO_DIR", "/app/data/audio"))


class SessionAudioWriter:
    """One instance per active WebSocket connection. Call write_frame() as
    Int16 PCM bytes arrive; call finalize() once when the session ends.
    """

    def __init__(self, session_id: str) -> None:
        self.session_id = session_id
        self._chunks: list[bytes] = []
        self._bytes_written = 0

        AUDIO_DIR.mkdir(parents=True, exist_ok=True)
        self.path = AUDIO_DIR / f"{session_id}.wav"

    def write_frame(self, raw_pcm16_bytes: bytes) -> None:
        self._chunks.append(raw_pcm16_bytes)
        self._bytes_written += len(raw_pcm16_bytes)

    def current_offset_seconds(self) -> float:
        """How many seconds of audio have been written so far -- used to
        timestamp each turn's position within the eventual recording."""
        bytes_per_second = SAMPLE_RATE * 2  # Int16 mono
        return self._bytes_written / bytes_per_second

    def finalize(self) -> tuple[Path, float]:
        """Normalize the whole recording's loudness, write the WAV file,
        and return (path, total_duration_seconds)."""
        import wave

        duration = self.current_offset_seconds()

        if self._chunks:
            raw = b"".join(self._chunks)
            int16 = np.frombuffer(raw, dtype="<i2")
            float_pcm = (int16.astype(np.float32) / 32768.0)

            normalized = normalize_loudness_windowed(float_pcm, sample_rate=SAMPLE_RATE)

            out_int16 = np.clip(normalized * 32768.0, -32768, 32767).astype("<i2")
            frames = out_int16.tobytes()
        else:
            frames = b""

        with wave.open(str(self.path), "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(SAMPLE_RATE)
            wav.writeframes(frames)

        self._chunks = []  # free the memory now that it's on disk
        return self.path, duration

    def discard(self) -> None:
        """Session ended with no usable content (e.g. connection dropped
        instantly) -- nothing was ever written to disk (buffering is all
        in memory until finalize()), so this just drops the buffer."""
        self._chunks = []


def audio_path_for(session_id: str) -> Path:
    return AUDIO_DIR / f"{session_id}.wav"
