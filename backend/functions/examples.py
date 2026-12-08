"""Similar past translations, handed to the AI as examples.

Translation memory only reuses a past translation when the new text is
near-identical (>= 92%), because reusing a merely similar sentence
word-for-word can change the meaning. This module covers the space below
that: it finds the few most similar past pairs -- even at 40-90%
similarity -- and shows them to the model as reference, so it follows the
same terminology and style while still translating the new text itself.

Source of examples: the translation memory bucket for the same language
pair and setting (imported story pairs plus the user's own translations,
verified ones preferred). Multi-line records whose line counts match on
both sides are also indexed line by line, since a single matching line is
a far better example than a whole paragraph that happens to contain it.

Only used for the settings in EXAMPLE_CONTEXTS (default "wmd"): the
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
    c.strip().lower() for c in os.getenv("EXAMPLE_CONTEXTS", "wmd").split(",") if c.strip()
}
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
        self.units: list[tuple[str, str, bool, set[str]]] = []  # (source, target, verified, bigrams)
        self.postings: dict[str, list[int]] = defaultdict(list)
        self.df: Counter = Counter()
        self.seen_sources: set[str] = set()

    def add_record(self, record: dict) -> None:
        source = (record.get("source_text") or "").strip()
        target = (record.get("translated_text") or "").strip()
        if not source or not target:
            return
        verified = bool(record.get("verified"))
        pairs = [(source, target)]
        # Finer pieces, only where both sides split into the same count --
        # otherwise there's no telling which piece translates which.
        for splitter in (_split_lines, split_sentences):
            src_parts, tgt_parts = splitter(source), splitter(target)
            if len(src_parts) > 1 and len(src_parts) == len(tgt_parts):
                pairs += list(zip(src_parts, tgt_parts))
        for s, t in pairs:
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
            self.units.append((s, t, verified, grams))
            for g in grams:
                self.postings[g].append(idx)
                self.df[g] += 1

    def search(self, text: str, limit: int) -> list[tuple[float, str, str]]:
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
            source, target, verified, grams = self.units[idx]
            unit_norm = math.sqrt(sum(idf(g) ** 2 for g in grams))
            # Cosine favours units of similar size; coverage (how much of
            # the query this unit contains) keeps a short query that sits
            # inside a longer past paragraph from scoring near zero.
            cosine = overlap / (query_norm * unit_norm)
            coverage = overlap / (query_norm ** 2)
            score = 0.5 * cosine + 0.5 * coverage
            if verified:
                score *= 1.15
            scored.append((score, source, target))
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
    records = memory.records_for(source_lang, target_lang, context)
    key = (source_lang, target_lang, context)
    with _lock:
        index = _indexes.get(key)
        if index is None or index.generation != memory.generation:
            index = _indexes[key] = _BucketIndex(memory.generation)
        # The bucket only grows between invalidations: index the new tail.
        for _, record in records[index.indexed_records:]:
            index.add_record(record)
        index.indexed_records = len(records)
        hits = index.search(text, limit)
    return [{"source": s, "target": t, "score": round(score, 2)} for score, s, t in hits]


def build_examples_block(examples: list[dict], source_name: str, target_name: str) -> str:
    if not examples:
        return ""
    lines = [
        "PAST TRANSLATIONS FROM THIS SETTING (similar texts translated before -- reuse their "
        "terminology, names and style, but translate the NEW text faithfully: where its meaning "
        "differs from an example, follow the new text, not the example):",
    ]
    for i, ex in enumerate(examples, start=1):
        lines.append(f"Example {i}\n{source_name}: {ex['source']}\n{target_name}: {ex['target']}")
    return "\n\n".join(lines) + "\n\n"
