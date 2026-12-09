"""Similar past translations, handed to the AI as examples.

Translation memory only reuses a past translation when the new text is
near-identical (>= 92%), because reusing a merely similar sentence
word-for-word can change the meaning. This module covers the space below
that: it finds the few most similar past pairs -- even at 40-90%
similarity -- and shows them to the model as reference, so it follows the
same terminology and style while still translating the new text itself.

Source of examples: the translation memory bucket for the same language
pair and setting (imported reference pairs plus the user's own translations,
verified ones preferred). Multi-line records whose line counts match on
both sides are also indexed line by line, since a single matching line is
a far better example than a whole paragraph that happens to contain it.

Only used for the settings in EXAMPLE_CONTEXTS in .env (none by default): the
examples are sent to the AI provider along with the text, so this stays
opt-in per setting.

Matching: character bigrams weighted by rarity (IDF), cosine similarity.
Bigrams need no tokenizer, so Korean, Chinese and Japanese work the same
way as English.
"""

import math
import os
import threading
from collections import Counter, defaultdict
from typing import Optional

from functions.tokenize import split_sentences
from functions.translationMemory import get_memory

EXAMPLE_CONTEXTS = {
    c.strip().lower() for c in os.getenv("EXAMPLE_CONTEXTS", "").split(",") if c.strip()
}
# The language the opted-in material was written in. Pairs between two
# other languages are linked through it (see _anchored_index).
ORIGINAL_LANG = os.getenv("EXAMPLE_ORIGINAL_LANG", "ko")
MAX_EXAMPLES = 3
MIN_SCORE = 0.35
MAX_EXAMPLE_CHARS = 1500  # per side; longer units are only indexed in pieces
# Bigrams in more than this share of units ("니다", "th") say nothing about
# similarity and would make every query touch most of the index.
COMMON_BIGRAM_SHARE = 0.15


def _bigrams(text: str) -> set[str]:
    t = " ".join(text.lower().split())
    return {t[i:i + 2] for i in range(len(t) - 1) if not t[i:i + 2].isspace()}


def _split_lines(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines() if line.strip()]


class _BucketIndex:
    def __init__(self, generation: int) -> None:
        self.generation = generation
        self.indexed_records = 0
        # (source, target, verified, bigrams, korean original or None)
        self.units: list[tuple[str, str, bool, set[str], Optional[str]]] = []
        self.postings: dict[str, list[int]] = defaultdict(list)
        self.df: Counter = Counter()
        self.seen_sources: set[str] = set()
        self.signature: tuple = ()

    def add_record(self, record: dict) -> None:
        self.add_pair(record.get("source_text") or "", record.get("translated_text") or "",
                      bool(record.get("verified")))

    def add_pair(self, source: str, target: str, verified: bool, korean: Optional[str] = None) -> None:
        source, target = source.strip(), target.strip()
        if not source or not target:
            return
        texts = [source, target] + ([korean.strip()] if korean else [])
        groups = [texts]
        # Finer pieces, only where every side splits into the same count --
        # otherwise there's no telling which piece translates which.
        for splitter in (_split_lines, split_sentences):
            parts = [splitter(t) for t in texts]
            if len(parts[0]) > 1 and all(len(p) == len(parts[0]) for p in parts):
                groups += [list(g) for g in zip(*parts)]
        for group in groups:
            s, t = group[0], group[1]
            k = group[2] if korean else None
            if len(s) > MAX_EXAMPLE_CHARS or len(t) > MAX_EXAMPLE_CHARS * 2:
                continue
            key = " ".join(s.lower().split())
            if key in self.seen_sources:
                continue
            self.seen_sources.add(key)
            grams = _bigrams(s)
            if not grams:
                continue
            idx = len(self.units)
            self.units.append((s, t, verified, grams, k))
            for g in grams:
                self.postings[g].append(idx)
                self.df[g] += 1

    def search(self, text: str, limit: int) -> list[tuple[float, str, str, Optional[str]]]:
        n = len(self.units)
        if not n:
            return []
        idf = lambda g: math.log(1 + n / (1 + self.df.get(g, 0)))  # noqa: E731
        query = _bigrams(text)
        if not query:
            return []
        query_norm = math.sqrt(sum(idf(g) ** 2 for g in query))
        common = max(20, int(n * COMMON_BIGRAM_SHARE))

        shared: dict[int, float] = defaultdict(float)
        for g in query:
            posting = self.postings.get(g)
            if not posting or len(posting) > common:
                continue
            w = idf(g) ** 2
            for idx in posting:
                shared[idx] += w
        if not shared:
            return []

        # Only fully score the most promising candidates.
        top = sorted(shared.items(), key=lambda kv: kv[1], reverse=True)[:200]
        scored = []
        for idx, overlap in top:
            source, target, verified, grams, korean = self.units[idx]
            unit_norm = math.sqrt(sum(idf(g) ** 2 for g in grams))
            # Cosine favours units of similar size; coverage (how much of
            # the query this unit contains) keeps a short query that sits
            # inside a longer past paragraph from scoring near zero.
            cosine = overlap / (query_norm * unit_norm)
            coverage = overlap / (query_norm ** 2)
            score = 0.5 * cosine + 0.5 * coverage
            if verified:
                score *= 1.15
            scored.append((score, source, target, korean))
        scored.sort(key=lambda x: x[0], reverse=True)
        return [s for s in scored if s[0] >= MIN_SCORE][:limit]


_indexes: dict[tuple, _BucketIndex] = {}
_lock = threading.Lock()


def applies_to(context: Optional[str]) -> bool:
    return (context or "").strip().lower() in EXAMPLE_CONTEXTS


def find_examples(text: str, source_lang: str, target_lang: str, context: str,
                  limit: int = MAX_EXAMPLES) -> list[dict]:
    """Up to `limit` similar past pairs, most similar first:
    [{"source": ..., "target": ..., "score": 0.71}]. Empty when the setting
    isn't opted in or nothing is similar enough."""
    if not applies_to(context) or not text.strip():
        return []
    memory = get_memory()
    with _lock:
        if ORIGINAL_LANG in (source_lang, target_lang):
            index = _direct_index(memory, source_lang, target_lang, context)
        else:
            index = _anchored_index(memory, source_lang, target_lang, context)
        hits = index.search(text, limit)
    return [{"source": s, "target": t, "korean": k, "score": round(score, 2)} for score, s, t, k in hits]


def _direct_index(memory, source_lang: str, target_lang: str, context: str) -> _BucketIndex:
    records = memory.records_for(source_lang, target_lang, context)
    key = (source_lang, target_lang, context)
    index = _indexes.get(key)
    if index is None or index.generation != memory.generation:
        index = _indexes[key] = _BucketIndex(memory.generation)
    # The bucket only grows between invalidations: index the new tail.
    for _, record in records[index.indexed_records:]:
        index.add_record(record)
    index.indexed_records = len(records)
    return index


def _anchored_index(memory, source_lang: str, target_lang: str, context: str) -> _BucketIndex:
    """Neither side is Korean (e.g. English -> Chinese). The material was
    written in Korean and translated into each language separately, so
    direct English-Chinese pairs are few -- but an English and a Chinese
    translation of the SAME Korean paragraph form a pair too, with the
    Korean original alongside as the authoritative meaning."""
    direct = memory.records_for(source_lang, target_lang, context)
    to_korean = memory.records_for(source_lang, ORIGINAL_LANG, context)
    from_korean = memory.records_for(ORIGINAL_LANG, target_lang, context)
    signature = (memory.generation, len(direct), len(to_korean), len(from_korean))
    key = (source_lang, target_lang, context, "anchored")
    index = _indexes.get(key)
    if index is not None and index.signature == signature:
        return index

    index = _indexes[key] = _BucketIndex(memory.generation)
    index.signature = signature
    for _, record in direct:
        index.add_record(record)
    by_korean: dict[str, tuple[str, bool]] = {}
    for _, record in from_korean:
        korean_key = " ".join((record.get("source_text") or "").split())
        if korean_key:
            by_korean[korean_key] = (record.get("translated_text") or "", bool(record.get("verified")))
    for _, record in to_korean:
        korean = record.get("translated_text") or ""
        match = by_korean.get(" ".join(korean.split()))
        if match:
            target, verified = match
            index.add_pair(record.get("source_text") or "", target,
                           verified and bool(record.get("verified")), korean=korean)
    return index


def build_examples_block(examples: list[dict], source_name: str, target_name: str) -> str:
    if not examples:
        return ""
    has_korean = any(ex.get("korean") for ex in examples)
    lines = [
        "PAST TRANSLATIONS FROM THIS SETTING (similar texts translated before -- reuse their "
        "terminology, names and style, but translate the NEW text faithfully: where its meaning "
        "differs from an example, follow the new text, not the example):"
        + (" This material was originally written in Korean; where an example shows the Korean "
           "original, that Korean is the authoritative meaning and nuance." if has_korean else ""),
    ]
    for i, ex in enumerate(examples, start=1):
        block = f"Example {i}\n"
        if ex.get("korean"):
            block += f"Korean original: {ex['korean']}\n"
        block += f"{source_name}: {ex['source']}\n{target_name}: {ex['target']}"
        lines.append(block)
    return "\n\n".join(lines) + "\n\n"
