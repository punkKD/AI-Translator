"""Speech-to-text via faster-whisper.

Runs locally on the NAS CPU -- no API cost per utterance, and audio never
leaves your network. The model is loaded once and kept in memory, since
loading takes several seconds.
"""

import os
import threading
from typing import Optional

import numpy as np
from faster_whisper import WhisperModel

# tiny | base | small | medium | large-v3
# On a NAS CPU, "base" is the sweet spot: roughly real-time with usable
# accuracy. "small" is noticeably better but around 2.5x slower.
MODEL_SIZE = os.getenv("WHISPER_MODEL", "base")
DEVICE = os.getenv("WHISPER_DEVICE", "cpu")
# int8 quantisation cuts memory use and speeds up CPU inference considerably.
COMPUTE_TYPE = os.getenv("WHISPER_COMPUTE_TYPE", "int8")
MODEL_CACHE = os.getenv("WHISPER_CACHE", "/app/models")

SAMPLE_RATE = 16_000

_model: Optional[WhisperModel] = None
_model_lock = threading.Lock()


def get_model() -> WhisperModel:
    """Return the shared model, loading it on first call."""
    global _model
    if _model is None:
        with _model_lock:
            if _model is None:
                _model = WhisperModel(
                    MODEL_SIZE,
                    device=DEVICE,
                    compute_type=COMPUTE_TYPE,
                    download_root=MODEL_CACHE,
                )
    return _model


def transcribe_pcm(pcm: np.ndarray, language: Optional[str] = None):
    """Transcribe float32 mono 16kHz audio.

    Returns (text, detected_language_code, language_probability, candidates).

    candidates is a ranked list of (language_code, probability) pairs, most
    likely first -- faster-whisper's TranscriptionInfo already computes a
    full probability distribution over every language it considered when it
    runs detection (language=None); this just surfaces the top few instead
    of discarding everything but the winner. Useful for showing "also
    considered: Japanese" in the UI, and for spotting exactly when Whisper's
    English bias (see the debug print below) is winning a genuinely close
    call rather than a clear one -- a close 2nd-place non-English candidate
    is a very different situation than English at 95%+.

    When a specific language was passed (not None), Whisper skips detection
    entirely, so candidates is just that one forced language.

    Pass language=None to let Whisper auto-detect.
    """
    model = get_model()

    segments, info = model.transcribe(
        pcm,
        language=language,
        beam_size=1,                       # greedy: much faster, fine for short utterances
        vad_filter=True,                   # trim leading/trailing silence
        condition_on_previous_text=False,  # prevents runaway repetition
    )

    text = " ".join(seg.text.strip() for seg in segments).strip()

    if info.all_language_probs:
        candidates = sorted(info.all_language_probs, key=lambda pair: pair[1], reverse=True)[:3]
        candidates = [(lang, float(prob)) for lang, prob in candidates]
    else:
        # Detection didn't run (a specific language was forced) -- report
        # that one language as the sole "candidate" rather than an empty list.
        candidates = [(info.language, float(info.language_probability))]

    # Temporary: see what Whisper actually decided and how confident it was.
    # Low probability (e.g. < 0.6) on a non-English clip is the signature of
    # Whisper's English bias overriding a genuine non-English utterance.
    print(f"[whisper] lang={info.language} confidence={info.language_probability:.3f} "
          f"top3={candidates} text={text[:40]!r}")

    return text, info.language, float(info.language_probability), candidates


def warm_up() -> None:
    """Run one throwaway inference so the first real utterance isn't slow."""
    silence = np.zeros(SAMPLE_RATE // 2, dtype=np.float32)
    try:
        transcribe_pcm(silence, language="en")
    except Exception:
        # Best-effort only; a warm-up failure must not stop the server booting.
        pass
