"""Local, offline-capable OCR using PaddleOCR.

IMPORTANT, read before trusting this file: this was written against
PaddleOCR's documented API but could NOT be run or tested in the
environment this was developed in (no network access to install the
~500MB+ paddlepaddle + model download). Every other file in this feature
was tested against real inputs; this one wasn't. Verify it actually works
on your NAS before relying on it, and expect to need small adjustments --
PaddleOCR's exact API has shifted somewhat across versions.

PaddleOCR ships separate per-language models rather than one model that
auto-detects across Korean/Chinese/English the way Whisper does. This
tries each of the three languages this app cares about and keeps whichever
result has the highest average per-line confidence -- slower than running
one model once, but avoids needing to already know the image's language
before OCR-ing it, which defeats the purpose. Tune this once you have real
timing numbers; if it's too slow in practice, the simplest fix is dropping
to just "ch" (which PaddleOCR's Chinese model also reads English
reasonably) plus "korean" -- two passes instead of three.
"""

from typing import Optional

_ocr_instances: dict = {}  # lang -> PaddleOCR instance, built lazily and reused


def _get_ocr(lang: str):
    """Lazily constructs and caches one PaddleOCR instance per language --
    each instance loads its own model into memory, so this avoids paying
    that cost more than once per language actually used.
    """
    if lang not in _ocr_instances:
        from paddleocr import PaddleOCR

        _ocr_instances[lang] = PaddleOCR(use_angle_cls=True, lang=lang, show_log=False)
    return _ocr_instances[lang]


def _ocr_one_language(image_path: str, lang: str) -> tuple[str, float]:
    """Returns (extracted_text, average_confidence) for one language's model."""
    ocr = _get_ocr(lang)
    result = ocr.ocr(image_path, cls=True)

    if not result or not result[0]:
        return "", 0.0

    lines = result[0]  # one image -> one list of [bbox, (text, confidence)]
    texts = [line[1][0] for line in lines]
    confidences = [line[1][1] for line in lines]

    avg_confidence = sum(confidences) / len(confidences) if confidences else 0.0
    return "\n".join(texts), avg_confidence


def extract_text_local(image_path: str) -> Optional[str]:
    """Runs local OCR across ko/ch/en models and returns the text from
    whichever had the highest average confidence. Returns None (not an
    exception) if PaddleOCR isn't installed/available at all, so callers
    can treat "no local OCR" as a normal, expected condition -- this
    feature is meant to degrade to Cohere Vision's own text-reading when
    unavailable, not to break the whole pipeline.
    """
    try:
        import paddleocr  # noqa: F401 -- just checking it's importable at all
    except ImportError:
        return None

    best_text = ""
    best_confidence = -1.0

    for lang in ("korean", "ch", "en"):
        try:
            text, confidence = _ocr_one_language(image_path, lang)
        except Exception:
            continue  # this language's model failed to load/run -- try the next

        if confidence > best_confidence and text.strip():
            best_text = text
            best_confidence = confidence

    return best_text if best_text else None
