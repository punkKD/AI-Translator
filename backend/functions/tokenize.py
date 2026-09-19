"""Tokenization for word alignment.

Word alignment needs the sentence split into "words" first. This is trivial
for space-delimited languages and genuinely hard for Chinese and Japanese,
which don't use spaces between words at all.

Honest limitation: for zh/ja this falls back to CHARACTER-level tokens
rather than real word segmentation. That still lets IBM Model 1 find
correspondences (e.g. individual characters that reliably co-occur with a
particular English word), but it's coarser than true word boundaries. If
alignment quality on these languages matters, swap this function's zh/ja
branch for a real segmenter -- `jieba` for Chinese, `fugashi`/`SudachiPy`
for Japanese -- the rest of the pipeline doesn't need to change.

Korean is treated as space-delimited: Korean text DOES use spaces between
words (unlike Chinese/Japanese), so whitespace tokenization is a reasonable
starting point even though Korean's rich morphology means a real
morphological analyzer (e.g. KoNLPy) would still improve results.
"""

import re
import unicodedata

# Chinese and Japanese don't segment on whitespace at all.
CHAR_LEVEL_LANGS = {"zh", "ja"}

_WORD_RE = re.compile(r"\w+", re.UNICODE)


def tokenize(text: str, lang: str) -> list[str]:
    text = unicodedata.normalize("NFKC", text or "").strip()
    if not text:
        return []

    lang = (lang or "").lower()

    if lang in CHAR_LEVEL_LANGS:
        return [ch for ch in text if not ch.isspace() and _is_wordlike(ch)]

    # Python's \w is Unicode-aware by default, so this also covers Arabic,
    # Hebrew, Persian, Greek, Cyrillic (Russian, Ukrainian), and Devanagari
    # (Hindi) reasonably well without any language-specific branching.
    return [tok.lower() for tok in _WORD_RE.findall(text)]


def _is_wordlike(ch: str) -> bool:
    category = unicodedata.category(ch)
    # Letter or number categories; excludes punctuation and symbols.
    return category[0] in ("L", "N")


# Sentence-ending punctuation: ASCII (. ! ?) plus the full-width forms
# Chinese and Japanese use (。！？), which don't necessarily have a space
# after them the way English does.
_SENTENCE_TERMINATOR_RE = re.compile(r"([.!?。！？]+)")


def split_sentences(text: str) -> list[str]:
    """Split text into sentences, terminator kept attached to the sentence
    it ends (so "Hello." stays "Hello.", not "Hello" + ".").

    Used by align_corpus.py to feed IBM Model 1 sentence-by-sentence pairs
    instead of a whole paragraph as one unit -- a word near the end of a
    long document has no real statistical relationship to a word at the
    very start, and treating the whole thing as one "sentence" pair adds
    noise the algorithm doesn't need. See align_corpus.py's load_corpus()
    for how this is actually used (including what happens when source and
    translated sentence counts don't match).

    Honest limitation: this is punctuation-based, so it doesn't understand
    abbreviations ("Mr. Smith" splits at the period) and doesn't attempt
    real sentence-boundary detection the way a proper NLP sentence
    tokenizer (e.g. spaCy's) would. Good enough to meaningfully shrink
    "sentence" pairs for alignment purposes; not linguistically perfect.
    """
    text = (text or "").strip()
    if not text:
        return []

    parts = _SENTENCE_TERMINATOR_RE.split(text)

    sentences = []
    buf = ""
    for part in parts:
        if _SENTENCE_TERMINATOR_RE.fullmatch(part):
            buf += part
            stripped = buf.strip()
            if stripped:
                sentences.append(stripped)
            buf = ""
        else:
            buf += part

    trailing = buf.strip()
    if trailing:
        sentences.append(trailing)

    return sentences
