"""Google Cloud Vision integration -- specifically for text REGION
detection (bounding boxes per block of text), which is the one thing
neither Cohere's vision model nor PaddleOCR's current usage here
provides: Cohere reasons over the whole image at once with no
coordinates, and imageOcr.py's PaddleOCR output is joined into one flat
string, discarding whatever box data it produced.

This module has ONE job -- detect_text_regions() -- and is deliberately
narrow in scope. It does NOT replace Cohere (still does all the
classification/translation reasoning, unchanged) or PaddleOCR (still the
accuracy-assist hint fed into Cohere's prompt, unchanged). This is the
foundation for a "wall of text" style region-selection feature: find
where distinct blocks of text are, so a user can pick which one they
actually want translated instead of the whole image being processed.

Uses the plain REST endpoint with a simple API key
(?key=YOUR_KEY), not the google-cloud-vision SDK -- confirmed via
Google's own docs that key-based auth works for images:annotate, and
this avoids adding a heavy new dependency for one focused call, matching
enrichment.py's existing urllib-only approach elsewhere in this project.
"""

import base64
import hashlib
import json
import os
import threading
import urllib.request
from collections import OrderedDict

GOOGLE_VISION_API_KEY = os.getenv("GOOGLE_VISION_API_KEY", "")

_HTTP_TIMEOUT = 8  # a detection call is heavier than enrichment.py's lookups,
                    # but should still fail fast rather than stall the UI


def _extract_block_text(block: dict) -> str:
    """Reconstructs a block's text from its paragraphs -> words -> symbols
    hierarchy. Paragraphs are joined with newlines; words within a
    paragraph are joined with spaces, since the symbol-level structure
    doesn't reliably carry word-boundary whitespace itself.
    """
    paragraph_texts = []
    for paragraph in block.get("paragraphs", []):
        word_texts = []
        for word in paragraph.get("words", []):
            symbols = word.get("symbols", [])
            word_texts.append("".join(s.get("text", "") for s in symbols))
        paragraph_texts.append(" ".join(word_texts))
    return "\n".join(t for t in paragraph_texts if t)


def _extract_vertices(bounding_box: dict) -> list[dict]:
    """Returns [{"x": .., "y": ..}, ...] -- the four corners, in the
    order Vision API returns them (normally top-left, top-right,
    bottom-right, bottom-left). A missing x or y (Vision omits a
    coordinate that's 0) is filled in as 0, matching the API's own
    documented convention rather than leaving it out entirely.
    """
    return [
        {"x": v.get("x", 0), "y": v.get("y", 0)}
        for v in bounding_box.get("vertices", [])
    ]


# The frontend calls /detect-regions and then, on the same photo,
# /translate/image -- which needs the same detection again for its OCR
# hint. Remembering the last few results by image hash means one photo
# costs one Vision call, not two. Only successful results are cached.
_CACHE_SIZE = 16
_cache: "OrderedDict[str, list[dict]]" = OrderedDict()
_cache_lock = threading.Lock()


def detect_text_regions(image_bytes: bytes) -> list[dict] | None:
    """Cached wrapper around _detect_text_regions_uncached(); same contract."""
    key = hashlib.sha256(image_bytes).hexdigest()
    with _cache_lock:
        if key in _cache:
            _cache.move_to_end(key)
            return _cache[key]

    regions = _detect_text_regions_uncached(image_bytes)
    if regions is not None:
        with _cache_lock:
            _cache[key] = regions
            while len(_cache) > _CACHE_SIZE:
                _cache.popitem(last=False)
    return regions


def _detect_text_regions_uncached(image_bytes: bytes) -> list[dict] | None:
    """Returns a list of {"text": str, "vertices": [...]} -- one entry
    per detected block of text, at the granularity a "which part of this
    do you want translated" UI would want to offer as separate tappable
    regions. Returns None (not an exception, and not an empty list) when
    the API key isn't configured or the call fails for any reason, so
    this feature degrades to "not offered" rather than breaking anything
    else -- exactly like every enrichment.py function.
    """
    if not GOOGLE_VISION_API_KEY:
        return None

    request_body = {
        "requests": [
            {
                "image": {"content": base64.b64encode(image_bytes).decode("ascii")},
                "features": [{"type": "DOCUMENT_TEXT_DETECTION"}],
            }
        ]
    }

    url = f"https://vision.googleapis.com/v1/images:annotate?key={GOOGLE_VISION_API_KEY}"
    req = urllib.request.Request(
        url,
        data=json.dumps(request_body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=_HTTP_TIMEOUT) as response:
            if response.status != 200:
                return None
            data = json.loads(response.read().decode("utf-8"))
    except Exception:
        return None

    try:
        annotation = data["responses"][0].get("fullTextAnnotation")
        if not annotation:
            return []  # a real response, genuinely no text found -- not a failure
        pages = annotation.get("pages", [])
    except (KeyError, IndexError, TypeError):
        return None  # unexpected response shape -- treat as a failed call, not a crash

    regions = []
    for page in pages:
        for block in page.get("blocks", []):
            text = _extract_block_text(block)
            if not text.strip():
                continue
            regions.append({
                "text": text,
                "vertices": _extract_vertices(block.get("boundingBox", {})),
            })

    return regions


def extract_full_text(image_bytes: bytes) -> str | None:
    """Returns all detected text in the image as one flat string (blocks
    joined with newlines), for use as an accuracy hint fed into Cohere's
    vision prompt -- the same role PaddleOCR's extract_text_local() plays
    in imageOcr.py, but backed by a verified, working integration rather
    than one that couldn't be tested at all. Returns None under the same
    conditions detect_text_regions() does (not configured, or the call
    failed) -- deliberately reuses that function rather than making a
    second API call, since the underlying detection is identical; this
    just changes how the result is shaped for a different caller.
    """
    regions = detect_text_regions(image_bytes)
    if regions is None:
        return None
    return "\n".join(r["text"] for r in regions) if regions else None
