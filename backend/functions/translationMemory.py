"""Translation memory -- reuse previous translations instead of re-asking
the model for text it has already translated.

This is a standard technique from CAT (computer-assisted translation) tools
like Trados or memoQ, not a machine-learning model: it's a lookup, not a
learned function. It's the most immediately useful thing to build on top of
the stored translation log, because:
  * Repeated or near-identical phrases (very common in "Restaurant" or
    "Office" contexts -- "Can I get the bill?", "Could you repeat that?")
    are served instantly, with zero API cost.
  * The SAME phrase always gets the SAME translation, which an LLM alone
    does not guarantee -- consistency matters more than most people expect
    for use like signage, menus, or repeated meeting phrases.

Matching happens per (source_lang, target_lang, context) bucket, since the
same source text can validly translate differently under a different
context (e.g. formal "Office" vs casual "Casual talk").
"""

import difflib
import threading
from dataclasses import dataclass
from typing import Optional

from functions.storage import iter_records

# Below this similarity, a fuzzy match is more likely to be misleading than
# helpful -- e.g. "Where is the bathroom?" vs "Where is the station?" would
# score fairly high on raw string similarity despite meaning something
# different. 0.92 requires near-identical wording, not just a similar shape.
FUZZY_THRESHOLD = 0.92


@dataclass
class MemoryHit:
    translated_text: str
    translator_notes: str
    detected_lang: str
    confidence: Optional[float]
    matched_source_text: str
    similarity: float  # 1.0 for an exact match


class TranslationMemory:
    """In-memory index rebuilt from the stored log, updated as it grows."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        # bucket key -> list of (normalized_source, record)
        self._buckets: dict[tuple, list[tuple[str, dict]]] = {}
        self._loaded = False

    def _bucket_key(self, source_lang: str, target_lang: str, context: str) -> tuple:
        return (source_lang, target_lang, context)

    def _normalize(self, text: str) -> str:
        return " ".join(text.strip().lower().split())

    def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        with self._lock:
            if self._loaded:
                return
            for record in iter_records():
                self._index(record)
            self._loaded = True

    def _index(self, record: dict) -> None:
        key = self._bucket_key(
            record.get("source_lang", ""),
            record.get("target_lang", ""),
            record.get("context", "General"),
        )
        normalized = self._normalize(record.get("source_text", ""))
        if not normalized:
            return
        self._buckets.setdefault(key, []).append((normalized, record))

    def add(self, record: dict) -> None:
        """Call this right after storage.record_translation() to keep the
        in-memory index in sync without a full reload."""
        self._ensure_loaded()
        with self._lock:
            self._index(record)

    def lookup(
        self,
        source_text: str,
        source_lang: str,
        target_lang: str,
        context: str = "General",
    ) -> Optional[MemoryHit]:
        self._ensure_loaded()

        normalized = self._normalize(source_text)
        if not normalized:
            return None

        key = self._bucket_key(source_lang, target_lang, context)
        candidates = self._buckets.get(key, [])
        if not candidates:
            return None

        # Exact match first -- cheap and unambiguous.
        for candidate_norm, record in candidates:
            if candidate_norm == normalized:
                return self._hit_from(record, similarity=1.0)

        # Fuzzy fallback: only worth the O(n) scan because a translation
        # memory bucket for one language pair + context is small in
        # practice (hundreds, not millions, of entries).
        best_ratio = 0.0
        best_record = None
        for candidate_norm, record in candidates:
            ratio = difflib.SequenceMatcher(None, normalized, candidate_norm).ratio()
            if ratio > best_ratio:
                best_ratio = ratio
                best_record = record

        if best_record is not None and best_ratio >= FUZZY_THRESHOLD:
            return self._hit_from(best_record, similarity=best_ratio)

        return None

    def _hit_from(self, record: dict, similarity: float) -> MemoryHit:
        return MemoryHit(
            translated_text=record.get("translated_text", ""),
            translator_notes=record.get("translator_notes", ""),
            detected_lang=record.get("source_lang", ""),
            confidence=record.get("confidence"),
            matched_source_text=record.get("source_text", ""),
            similarity=similarity,
        )


# Module-level singleton, mirroring the pattern used for the Whisper model --
# one shared index for the process's lifetime rather than rebuilding it per
# request.
_memory: Optional[TranslationMemory] = None


def get_memory() -> TranslationMemory:
    global _memory
    if _memory is None:
        _memory = TranslationMemory()
    return _memory
