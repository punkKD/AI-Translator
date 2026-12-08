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
import re
import threading
from dataclasses import dataclass
from typing import Optional

from functions.storage import iter_records
from functions.tokenize import split_sentences

# Below this similarity, a fuzzy match is more likely to be misleading than
# helpful -- e.g. "Where is the bathroom?" vs "Where is the station?" would
# score fairly high on raw string similarity despite meaning something
# different. 0.92 requires near-identical wording, not just a similar shape.
FUZZY_THRESHOLD = 0.92

# Only these channels hold real source->translation pairs. "image" records
# are summaries ("dish1; dish2; ...") of a whole scan, which would only
# pollute lookups.
INDEXED_CHANNELS = {"text", "realtime", "dictation", "imported"}

# A high similarity ratio says nothing about WHICH characters differ, and
# the ones that differ can flip the meaning: "meeting at 3pm" vs "4pm"
# scores 0.93, "i can go" vs "i can't go" 0.94. A fuzzy match is only
# trusted when every number and every negation marker is identical.
_NUMBER_RE = re.compile(r"\d+(?:[.,:]\d+)*")
_NEGATION_RE = re.compile(
    r"n't|\b(?:not|no|never|none|nothing|without|cannot)\b"  # en
    r"|안\s|않|못|없"  # ko
    r"|ない|ません|ず|ぬ"  # ja
    r"|不|没|沒|别|別|無|无|非",  # zh / shared CJK
    re.IGNORECASE,
)


def _meaning_critical_tokens(text: str) -> tuple[list[str], list[str]]:
    return _NUMBER_RE.findall(text), _NEGATION_RE.findall(text)


@dataclass
class MemoryHit:
    translated_text: str
    translator_notes: str
    detected_lang: str
    confidence: Optional[float]
    matched_source_text: str
    similarity: float  # 1.0 for an exact match
    verified: bool = False  # the user confirmed or corrected this translation
    record_id: Optional[str] = None


def _preference(record: dict) -> tuple:
    """Sort key among equally-good matches: verified first, then newest
    (a later correction of the same phrase beats an older one)."""
    return (bool(record.get("verified")), record.get("timestamp", ""))


class TranslationMemory:
    """In-memory index rebuilt from the stored log, updated as it grows."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        # bucket key -> list of (normalized_source, record)
        self._buckets: dict[tuple, list[tuple[str, dict]]] = {}
        self._loaded = False
        # Bumped whenever the index is dropped, so anything built on top of
        # a bucket (the examples index) knows to rebuild rather than extend.
        self.generation = 0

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

    def invalidate(self) -> None:
        """Drop the in-memory index so the next lookup rebuilds it from
        disk. Call after deleting records -- otherwise a translation the
        user deleted from History (often precisely because it was wrong)
        keeps being served from memory until the server restarts."""
        with self._lock:
            self._buckets = {}
            self._loaded = False
            self.generation += 1

    def _index(self, record: dict) -> None:
        if record.get("channel", "text") not in INDEXED_CHANNELS:
            return
        verified = bool(record.get("verified"))
        # Unverified records that only REPEAT an existing memory hit, or
        # whose translation a glossary rule shaped, add nothing reliable --
        # once verified by the user they're trustworthy either way.
        if not verified and (record.get("from_memory") or record.get("glossary_applied") or record.get("from_glossary")):
            return
        if record.get("formality"):
            return  # a forced register must not answer requests that didn't ask for it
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

    def records_for(self, source_lang: str, target_lang: str, context: str) -> list[tuple[str, dict]]:
        """Every indexed (normalized_source, record) pair in one bucket, in
        the order they were added. The list only ever grows until the next
        invalidate(), so callers can index it incrementally by length."""
        self._ensure_loaded()
        return self._buckets.get(self._bucket_key(source_lang, target_lang, context), [])

    def lookup(
        self,
        source_text: str,
        source_lang: str,
        target_lang: str,
        context: str = "General",
        verified_only: bool = False,
    ) -> Optional[MemoryHit]:
        """verified_only: only return translations the user confirmed --
        used when a glossary rule applies, since an unverified cached
        translation may predate the rule, but a verified one was approved
        by the user."""
        self._ensure_loaded()

        normalized = self._normalize(source_text)
        if not normalized:
            return None

        key = self._bucket_key(source_lang, target_lang, context)
        candidates = self._buckets.get(key, [])
        if verified_only:
            candidates = [(n, r) for n, r in candidates if r.get("verified")]
        if not candidates:
            return None

        # Exact match first -- cheap and unambiguous. When the same text was
        # translated more than once, prefer the verified, then newest one.
        exact = [record for candidate_norm, record in candidates if candidate_norm == normalized]
        if exact:
            return self._hit_from(max(exact, key=_preference), similarity=1.0)

        # Fuzzy fallback: only worth the O(n) scan because a translation
        # memory bucket for one language pair + context is small in
        # practice (hundreds, not millions, of entries).
        best_ratio = 0.0
        best_record = None
        critical = _meaning_critical_tokens(normalized)
        for candidate_norm, record in candidates:
            if _meaning_critical_tokens(candidate_norm) != critical:
                continue  # differs in a number or negation -- never interchangeable
            ratio = difflib.SequenceMatcher(None, normalized, candidate_norm).ratio()
            if ratio > best_ratio or (
                ratio == best_ratio and best_record is not None and _preference(record) > _preference(best_record)
            ):
                best_ratio = ratio
                best_record = record

        if best_record is not None and best_ratio >= FUZZY_THRESHOLD:
            return self._hit_from(best_record, similarity=best_ratio)

        return None

    def lookup_all_sentences(
        self,
        source_text: str,
        source_lang: str,
        target_lang: str,
        context: str = "General",
    ) -> Optional[MemoryHit]:
        """Sentence-level version of lookup(): only returns a result when
        EVERY sentence in source_text has its own hit, so a multi-sentence
        passage can be served entirely from memory even if the exact
        multi-sentence text (as one string) was never seen before -- e.g.
        two previously-translated sentences typed together for the first
        time in that combination.

        Returns None (falls through to the normal whole-text path) the
        moment ANY sentence lacks a hit. Deliberately does NOT translate
        some sentences from memory and others fresh in the same request --
        that would fragment a coherent passage's context exactly the way a
        naive sentence-by-sentence translator would, for a case (a genuine
        mix of old and new content) where a whole-passage Cohere call that
        actually sees the full surrounding context does better.
        """
        sentences = split_sentences(source_text)
        if len(sentences) <= 1:
            return None  # nothing to gain over the normal whole-text lookup

        hits = []
        for sentence in sentences:
            hit = self.lookup(sentence, source_lang, target_lang, context)
            if hit is None:
                return None
            hits.append(hit)

        combined_translation = " ".join(h.translated_text for h in hits)
        combined_notes = " ".join(h.translator_notes for h in hits if h.translator_notes)
        # Honest about overall confidence: reflects the WEAKEST individual
        # sentence match, not an average that could mask one poor fuzzy hit.
        worst_similarity = min(h.similarity for h in hits)

        return MemoryHit(
            translated_text=combined_translation,
            translator_notes=combined_notes,
            detected_lang=source_lang,
            confidence=None,
            matched_source_text=source_text,
            similarity=worst_similarity,
            verified=all(h.verified for h in hits),
        )

    def _hit_from(self, record: dict, similarity: float) -> MemoryHit:
        return MemoryHit(
            translated_text=record.get("translated_text", ""),
            translator_notes=record.get("translator_notes", ""),
            detected_lang=record.get("source_lang", ""),
            confidence=record.get("confidence"),
            matched_source_text=record.get("source_text", ""),
            similarity=similarity,
            verified=bool(record.get("verified")),
            record_id=record.get("id"),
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


def split_paragraphs(text: str) -> list[str]:
    """Splits text into paragraphs for consistency-checking against stored
    data. Tries blank-line breaks first (the conventional sense of
    "paragraph"); if that finds none (a single block with no blank lines),
    falls back to splitting on single newlines -- matching the imported
    story-letters corpus's own style, where each line is one complete
    thought rather than being separated by blank lines.
    """
    import re

    blank_line_split = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    if len(blank_line_split) > 1:
        return blank_line_split

    single_line_split = [p.strip() for p in text.split("\n") if p.strip()]
    return single_line_split if single_line_split else [text.strip()]


def apply_paragraph_consistency(
    source_text: str,
    translated_text: str,
    source_lang: str,
    target_lang: str,
    context: str = "General",
) -> tuple[str, int]:
    """Post-processing consistency pass: for each paragraph of the ORIGINAL
    input that has an established translation already sitting in memory,
    swap Cohere's freshly-generated version of that same paragraph back out
    for the established one -- rather than skipping the API call the way
    lookup()/lookup_all_sentences() do.

    This is a deliberately different design from those two: the WHOLE input
    still goes through translate_adaptive() untouched, so Cohere always
    sees full surrounding context and can handle genuinely new content
    naturally. Only AFTER translating does this nudge individual paragraphs
    back toward previously-established phrasing, for consistency with
    prior (often human-reviewed) translations of the same material.

    Safety rule, matching the same philosophy as build_pairs.py's
    line-count-match check: only replaces anything when the translated
    output has the SAME NUMBER of paragraphs as the input. Cohere isn't
    guaranteed to preserve paragraph count 1:1 (it could merge or split
    paragraphs for fluency), and positionally replacing under a mismatched
    count would risk swapping in the WRONG paragraph's established
    translation. When counts don't match, returns translated_text
    completely unchanged rather than guessing.

    Returns (possibly-corrected translated_text, count_of_paragraphs_replaced).
    """
    source_paragraphs = split_paragraphs(source_text)
    if len(source_paragraphs) <= 1:
        return translated_text, 0  # nothing to gain over the ordinary whole-text flow

    output_paragraphs = split_paragraphs(translated_text)
    if len(output_paragraphs) != len(source_paragraphs):
        return translated_text, 0  # unsafe to replace positionally -- return untouched

    memory = get_memory()
    replaced_count = 0
    corrected_paragraphs = list(output_paragraphs)

    for i, source_paragraph in enumerate(source_paragraphs):
        hit = memory.lookup(source_paragraph, source_lang, target_lang, context)
        if hit is not None:
            corrected_paragraphs[i] = hit.translated_text
            replaced_count += 1

    if replaced_count == 0:
        return translated_text, 0

    # Rejoin with the same separator style detected on the input side, so
    # a blank-line-paragraphed input stays blank-line-paragraphed, and a
    # single-newline-per-thought input stays that way too.
    separator = "\n\n" if "\n\n" in source_text else "\n"
    return separator.join(corrected_paragraphs), replaced_count
