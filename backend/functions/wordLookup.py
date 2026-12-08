"""Tap a word: what it means HERE, and its dictionary form.

A bare word translation fails a learner twice: "먹었어요" or "화장실이"
isn't the word you'd look up (먹다, 화장실), and a word with several
meanings gets the commonest one rather than the one in the sentence.
So the sentence goes along with the word, and the answer is the
dictionary form, the meaning in this sentence, and a line on whatever
grammar is attached (particle, tense, politeness ending).

Answers are cached in memory: the same word in the same sentence is
looked up often (re-opening a result, a menu scanned twice).
"""

import json
import re
import threading
from collections import OrderedDict

from functions.cohereCall import chat_with_retry
from functions.languages import name_for
from functions.sentenceCheck import CHECK_MODEL

MAX_WORD_CHARS = 60
MAX_SENTENCE_CHARS = 400
_CACHE_SIZE = 2000
_cache: "OrderedDict[tuple, dict]" = OrderedDict()
_lock = threading.Lock()

word_prompt = """Someone who speaks some {lang} tapped a word while reading and wants to know what it means. Answer in {explain}, briefly.

Word tapped: "{word}"
Sentence it appears in: "{sentence}"

Respond with ONLY a JSON object, no other text:
{{
  "lemma": "<the dictionary form in {lang} you would look up: strip particles and endings, un-conjugate verbs/adjectives (e.g. 먹었어요 -> 먹다, 화장실이 -> 화장실); same as the word if already basic>",
  "pos": "<part of speech in {explain}, one or two words>",
  "meaning": "<what it means IN THIS SENTENCE, in {explain}, 1-6 words>",
  "note": "<in {explain}, one short sentence on the grammar attached to the tapped form (e.g. '이 marks the subject', 'past tense, polite'), or empty string if none>",
  "other_meanings": ["<up to 3 other common meanings in {explain}, only if the word really has them>"]
}}"""


class LookupError_(Exception):
    pass


def lookup_word(word: str, lang: str, explain_lang: str = "en", sentence: str = "") -> dict:
    word = (word or "").strip()
    sentence = (sentence or "").strip()[:MAX_SENTENCE_CHARS] or word
    if not word:
        raise LookupError_("No word given.")
    if len(word) > MAX_WORD_CHARS:
        raise LookupError_("That's more than a word -- translate it instead.")

    key = (word, lang, explain_lang, sentence)
    with _lock:
        if key in _cache:
            _cache.move_to_end(key)
            return _cache[key]

    prompt = word_prompt.format(
        lang=name_for(lang), explain=name_for(explain_lang),
        word=word.replace('"', "'"), sentence=sentence.replace('"', "'"),
    )
    response = chat_with_retry(model=CHECK_MODEL, messages=[{"role": "user", "content": prompt}])
    result = parse_word_response(response.message.content[0].text, word)

    with _lock:
        _cache[key] = result
        while len(_cache) > _CACHE_SIZE:
            _cache.popitem(last=False)
    return result


def parse_word_response(raw: str, word: str) -> dict:
    match = re.search(r"\{.*\}", raw or "", re.DOTALL)
    try:
        data = json.loads(match.group(0)) if match else None
    except json.JSONDecodeError:
        data = None
    if not isinstance(data, dict) or not str(data.get("meaning") or "").strip():
        raise LookupError_("Couldn't read the lookup answer.")

    text = lambda v: str(v or "").strip()  # noqa: E731
    meaning = text(data.get("meaning"))
    others = [text(m) for m in data.get("other_meanings") or [] if text(m) and text(m).lower() != meaning.lower()][:3]
    return {
        "lemma": text(data.get("lemma")) or word,
        "pos": text(data.get("pos")),
        "meaning": meaning,
        "note": text(data.get("note")),
        "other_meanings": others,
    }
