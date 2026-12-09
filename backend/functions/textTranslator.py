import json
import re

from functions.cohereCall import *
from functions.languages import name_for, code_for, normalise_code
from functions.glossary import find_matches, find_hints, build_glossary_instruction, exact_match as glossary_exact_match
from functions import deeplClient
from concurrent.futures import ThreadPoolExecutor
metadata_prompt= """
If there is a specific context for the text, please use it but do not include in the translation. 
The context is for a better and more specific prompt only.
You are an expert literary translator and cultural bridge fluent in both {source_lang} and {target_lang}. Your goal is to translate the text below into {target_lang} while retaining maximum cultural nuance, social hierarchy, emotional subtext, and implied context.
Follow this exact three-step process:

1. METADATA ANALYSIS: Before translating, identify and list any:
   - Dropped pronouns or subjects and who they actually refer to.
   - Honorifics, speech levels, or registers used, and what they reveal about the relationship/social hierarchy between the speakers.
   - Culturally specific idioms, double meanings, or untranslatable concepts.

2. NUANCED TRANSLATION: Provide the final {target_lang} translation. Prioritize capturing the true tone, emotional weight, 
and subtext over a rigid literal, word-for-word translation. If a sentence requires extra words in {target_lang} to convey the 
original respect or sarcasm, include them naturally.

3. TRANSLATOR'S NOTES: Briefly explain any critical nuances or cultural context that were impossible to fully capture 
in the {target_lang} text.

{glossary_block}{examples_block}{formality_line}CONTEXT OF THE PIECE: {context}

TEXT TO TRANSLATE:{text}

Things to note: 
if a year is written in abbreviated form, write it out in full (e.g., 23년 → 2023).
Output the nuanced translation under the exact heading "**Translation:**", and any necessary translator's notes under their own exact heading "**Translator's Notes:**" -- both headings are required, even when there are no notes to add (in that case, write "None" under the notes heading rather than omitting it). Never append notes as plain text directly after the translation with no heading of their own.
Do not include any other headings or anything in this prompt in your final translation. 
if the input text is structured, segment it into paragraphs or bullet points in the translation to preserve the original structure.   
"""



FORMALITY_LINES = {
    "formal": "REGISTER: use a formal, polite register (e.g. Korean 존댓말/합니다체, Japanese です/ます, "
              "Chinese 您, French/Spanish vous/usted), whatever the source's register.",
    "casual": "REGISTER: use a casual, friendly register (e.g. Korean 반말, Japanese plain form, "
              "Chinese 你, French/Spanish tu/tú), whatever the source's register.",
}


def formality_line(formality: str | None) -> str:
    line = FORMALITY_LINES.get((formality or "").lower())
    return f"{line}\n" if line else ""


def translate_adaptive(text: str, source_lang: str, target_lang: str, context: str = "General",
                       examples: list[dict] | None = None, formality: str | None = None):
    """examples: similar past pairs from functions.examples -- shown to the
    model as reference for terminology and style. formality: "formal",
    "casual", or None/"auto" to follow the source."""
    from functions.examples import build_examples_block

    # Glossary check runs on the RAW codes/context (e.g. "ko", "myorg") --
    # before name_for() converts them for the prompt's own readability.
    glossary_matches = find_matches(text, source_lang, target_lang, context)
    glossary_block = build_glossary_instruction(
        glossary_matches, find_hints(text, source_lang, target_lang, context), name_for(target_lang))
    examples_block = build_examples_block(examples or [], name_for(source_lang), name_for(target_lang))

    # Prompts read better with full names ("Korean") than codes ("ko").
    direct_prompt = metadata_prompt.format(
        source_lang=name_for(source_lang),
        target_lang=name_for(target_lang),
        context=context,
        text=text,
        glossary_block=glossary_block,
        examples_block=examples_block,
        formality_line=formality_line(formality),
    )
    direct_res = chat_with_retry(model="command-a-translate", messages=[{"role": "user", "content": direct_prompt}])
    direct_translation = direct_res.message.content[0].text

    return direct_translation
def _script_based_guess(text: str):
    """Zero-cost fallback using character-range script detection, tried
    BEFORE resorting to an LLM call when langdetect fails.

    langdetect is a statistical model that frequently throws or produces
    unreliable results on exactly the kind of short phrases this app sees
    constantly ("안녕.", "네가 해야지.") -- for text clearly dominated by
    one script (Hangul, CJK ideographs, or Latin letters), there's no need
    to spend an API call just to confirm what a character count already
    answers for free, instantly, with no network round-trip. Only
    genuinely ambiguous text (no clear script majority -- mixed scripts,
    or something outside ko/zh/en entirely) returns None, falling through
    to the LLM as a real last resort rather than the default path.
    """
    hangul = cjk = kana = latin = 0
    for ch in text:
        code = ord(ch)
        if 0xAC00 <= code <= 0xD7A3 or 0x1100 <= code <= 0x11FF or 0x3130 <= code <= 0x318F:
            hangul += 1
        elif 0x3040 <= code <= 0x30FF or 0x31F0 <= code <= 0x31FF or 0xFF66 <= code <= 0xFF9F:
            # Hiragana, katakana (incl. extensions and half-width forms).
            kana += 1
        elif 0x4E00 <= code <= 0x9FFF or 0x3400 <= code <= 0x4DBF:
            cjk += 1
        elif ch.isascii() and ch.isalpha():
            latin += 1

    total = hangul + cjk + kana + latin
    if total == 0:
        return None

    # Kana only exists in Japanese, and Japanese mixes it with kanji (CJK
    # ideographs) -- so any kana means the ideographs are Japanese too.
    # Without this, "焼き鳥丼" counted as 3 Chinese characters and was
    # detected as Chinese at 100%. Text made ONLY of ideographs
    # ("味噌汁") is genuinely ambiguous between Chinese and Japanese and
    # still falls to "zh" here; callers with more text (a whole menu)
    # should detect on all of it so any kana elsewhere settles it.
    if kana:
        counts = {"ko": hangul, "ja": cjk + kana, "en": latin}
    else:
        counts = {"ko": hangul, "zh": cjk, "en": latin}
    lang = max(counts, key=counts.get)
    confidence = counts[lang] / total
    if confidence < 0.7:  # no clear majority -- genuinely ambiguous, let the LLM decide
        return None
    return lang, confidence


def detect_language(text: str):
    """Detect the language of typed text -- the single best guess.

    Returns (iso_code, confidence_float) -- e.g. ("ko", 0.99).

    Delegates to detect_languages() and takes the top candidate, so both
    functions share one detection path rather than drifting apart.

    NOTE: this replaces the previous LLM-based detector, which asked the model
    to "detect the language and provide a confidence score". That returned a
    prose paragraph instead of a code, so detected_lang reached the UI as a
    sentence labelFor() could not resolve. It also read confidence from
    content[1], which the API only populates in specific cases -- the source
    of the earlier "Field required: confidence" ValidationError.
    """
    candidates = detect_languages(text, top_n=1)
    if not candidates:
        return "unknown", 0.0
    return candidates[0]


def detect_languages(text: str, top_n: int = 3):
    """Ranked language candidates for typed text, most likely first.

    Returns up to top_n (iso_code, confidence_float) pairs -- e.g.
    [("ko", 0.94), ("ja", 0.04), ("en", 0.01)]. Lets the UI show "also
    considered: Japanese" rather than presenting one guess as if it were
    certain, which matters most on short or mixed-script text where
    langdetect's top pick can be a close call.

    langdetect's detect_langs() already returns every candidate it
    considered, sorted -- this just normalises the codes and truncates to
    top_n rather than discarding everything past the first result the way
    the original detect_language() did.

    _script_based_guess() is tried FIRST, not as a fallback for when
    langdetect throws -- a real production bug found via actual use, not
    assumed in advance: pure-CJK text with zero Hangul characters was
    detected as Korean at a suspiciously exact "100%" confidence.
    langdetect didn't throw on that input at all; it ran successfully and
    just got the wrong answer. langdetect is a statistical n-gram model,
    not a script-aware one, and it has well-documented trouble
    distinguishing Chinese/Japanese/Korean on short or unusual text,
    sometimes with badly miscalibrated high confidence -- exactly the
    "100%" that gave this one away. Deterministic character-range
    detection is strictly more trustworthy than a statistical guess
    whenever it has a confident answer at all, so it goes first, and
    langdetect is now the fallback for genuinely mixed-script or
    non-ko/zh/en text that script-detection can't confidently resolve --
    the case it's actually good at.
    """
    stripped = (text or "").strip()
    if not stripped:
        return []

    guess = _script_based_guess(stripped)
    if guess is not None:
        return [guess]

    from langdetect import DetectorFactory, detect_langs

    # Without a fixed seed langdetect is non-deterministic on short strings.
    DetectorFactory.seed = 0

    try:
        results = detect_langs(stripped)  # already sorted, most likely first
        return [(normalise_code(r.lang), float(r.prob)) for r in results[:top_n]]
    except Exception:
        # langdetect itself failed outright (not just "gave a wrong
        # answer" -- an actual exception) on text script-detection
        # couldn't resolve either. Last resort: the LLM.
        code, conf = detect_language_llm(stripped)
        return [(code, conf)] if code != "unknown" else []


def detect_language_llm(text: str):
    """LLM fallback for detection, constrained to return a bare ISO code."""
    prompt = (
        "Identify the language of the text below. "
        "Reply with ONLY the two-letter ISO 639-1 code (e.g. en, ko, zh). "
        "No explanation, no punctuation.\n\n"
        f"TEXT: {text}"
    )
    try:
        response = chat_with_retry(
            model="command-a-translate",
            messages=[{"role": "user", "content": prompt}],
        )
        raw = response.message.content[0].text.strip().lower()
        # Guard against the model ignoring the instruction and replying in prose.
        candidate = raw.split()[0].strip(".,:;\"\'") if raw else ""
        if len(candidate) in (2, 5):  # "en" or "zh-cn"
            return normalise_code(candidate), 0.5
        return normalise_code(code_for(raw)), 0.5
    except Exception:
        return "unknown", 0.0


# Speech is short and conversational. Running the full nuanced prompt on every
# spoken sentence would add seconds of latency and produce translator's notes
# nobody reads mid-conversation, so realtime uses this stripped-down prompt.
speech_prompt = """Translate the following spoken sentence from {source_lang} into {target_lang}.
This is live speech from a conversation, so keep it natural and colloquial.
{context_line}
{formality_line}{glossary_block}Reply with the translation ONLY: no preamble, no headings, no notes, no quotation marks.

SENTENCE: {text}"""


def translate_speech(
    text: str,
    source_lang: str,
    target_lang: str,
    context: str = "General",
    formality: str | None = None,
) -> str:
    """Fast, notes-free translation of a single spoken utterance.

    Tries DeepL first (sub-second, glossary terms still enforced); falls
    back to Cohere when DeepL isn't configured, doesn't support the
    language, or fails.

    `context` is the conversation setting ("Office", "Restaurant", a custom
    description, etc). "General" is omitted from the prompt entirely so the
    model isn't nudged toward a specific register when none was requested.
    """
    fast = deeplClient.translate_text(text, source_lang, target_lang, context, formality=formality)
    if fast:
        return fast
    return _translate_speech_cohere(text, source_lang, target_lang, context, formality)


def _translate_speech_cohere(text: str, source_lang: str, target_lang: str, context: str = "General",
                             formality: str | None = None) -> str:
    context_line = "" if context == "General" else f"SETTING: {context}\n"
    glossary_block = build_glossary_instruction(
        find_matches(text, source_lang, target_lang, context),
        find_hints(text, source_lang, target_lang, context), name_for(target_lang))

    prompt = speech_prompt.format(
        source_lang=name_for(source_lang),
        target_lang=name_for(target_lang),
        context_line=context_line,
        formality_line=formality_line(formality),
        glossary_block=glossary_block,
        text=text,
    )
    res = chat_with_retry(model="command-a-translate", messages=[{"role": "user", "content": prompt}])
    return res.message.content[0].text.strip().strip('"')


batch_dish_prompt = """Translate each of these {source_lang} dish/menu-item names into {target_lang}. These are short menu items, not full sentences -- keep translations natural and concise, the way they'd appear on a menu.

{glossary_block}Respond with ONLY a JSON object, no other text, mapping each item's NUMBER to its translation:
{{
  "1": "<translation of item 1>",
  "2": "<translation of item 2>"
}}

Names to translate:
{names_block}
"""

# A single batch call has no size limit of its own, but the MODEL does --
# command-a-translate's context window is a few thousand tokens, and a
# real menu can have 100+ dishes. Found via an actual production error
# (TOO_MANY_TOKENS, a single 104-dish menu alone exceeding the limit by
# ~900 tokens) rather than assumed in advance: fixing the call-count
# problem by batching everything into one prompt just moves the ceiling
# from "too many calls" to "too many tokens in one call" once a menu gets
# large enough. Chunking keeps both fixed at once -- still far fewer
# calls than one-per-dish, but each individual call stays safely sized.
# Conservative on purpose: dish names are short, but CJK text often costs
# more tokens per character than the character count alone suggests, and
# a chunk that's merely "probably fine" isn't good enough once it's
# already failed once at 104 dishes.
BATCH_CHUNK_SIZE = 25

# Chunks are independent, so they're translated in parallel rather than one
# after another -- a 104-dish menu's 5 chunks take about as long as 1.
# Capped because Cohere's trial key allows 20 calls/minute; cohereCall.py
# separately caps concurrent Cohere calls across the whole app.
PARALLEL_CHUNKS = 4


def _map_chunks(fn, chunks):
    """Runs fn over chunks in parallel, preserving order."""
    if len(chunks) <= 1:
        return [fn(c) for c in chunks]
    with ThreadPoolExecutor(max_workers=min(PARALLEL_CHUNKS, len(chunks))) as pool:
        return list(pool.map(fn, chunks))


def _chunked(items, size):
    for i in range(0, len(items), size):
        yield items[i:i + size]


def translate_dishes_batch(
    dish_names: list[str],
    source_lang: str,
    target_lang: str,
    context: str = "General",
) -> dict[str, str]:
    """Translates a whole list of dish names using as few Cohere calls as
    possible -- the difference between a 12-dish menu costing 12
    translation calls versus 1 (or, for a very large menu, a handful),
    which is the actual fix for a trial key's shared rate limit (the
    limit doesn't care whether a call was for text or vision, only how
    many total calls happened).

    Splits into chunks of BATCH_CHUNK_SIZE dishes rather than one
    unbounded call, so a large menu doesn't trade the rate-limit problem
    for a token-limit one -- each chunk is translated with its own call
    (and its own fallback below), so one oversized/failed chunk doesn't
    take down dishes in a different chunk that translated fine.

    Falls back to translating each dish individually via translate_speech()
    if a given chunk's batched response can't be parsed for any reason --
    rare, but means a single malformed response degrades to the old
    (slower, more call-hungry) behavior for just that chunk, not the
    whole menu.
    """
    if not dish_names:
        return {}

    # A dish name that IS a glossary term needs no translation call at all.
    result: dict[str, str] = {}
    for name in dish_names:
        forced = glossary_exact_match(name, source_lang, target_lang, context)
        if forced is not None:
            result[name] = forced
    dish_names = [n for n in dish_names if n not in result]
    if not dish_names:
        return result

    # DeepL first: it takes the names as a plain array (50 per request,
    # requests sent in parallel) and answers in well under a second.
    fast = deeplClient.translate_texts(
        dish_names, source_lang, target_lang, context,
        hint="These are dish and drink names from a restaurant menu",
    )
    if fast:
        result.update(zip(dish_names, fast))
        return result

    chunks = list(_chunked(dish_names, BATCH_CHUNK_SIZE))
    for part in _map_chunks(lambda c: _translate_dish_chunk(c, source_lang, target_lang, context), chunks):
        result.update(part)
    return result


def _translate_dish_chunk(
    dish_names: list[str],
    source_lang: str,
    target_lang: str,
    context: str,
) -> dict[str, str]:
    # Collected across EVERY dish name in this chunk, not just the first --
    # a real gap found via review, not assumed away: translate_adaptive()
    # and translate_speech() both already apply the glossary, but this
    # batch path (added later, for the rate-limit fix) never did, so a
    # forced-translation rule could silently fail to apply to menu dishes
    # even though it worked correctly everywhere else in the app.
    # Deduplicated by term, since the same glossary entry could easily
    # match more than one dish name in the same chunk (e.g. a house term
    # that appears in several dish names), and repeating an identical
    # instruction line for each match would just be prompt noise.
    seen_terms = set()
    glossary_matches = []
    for name in dish_names:
        for m in find_matches(name, source_lang, target_lang, context):
            if m["term"] not in seen_terms:
                seen_terms.add(m["term"])
                glossary_matches.append(m)
    glossary_block = build_glossary_instruction(glossary_matches)

    # Numbered rather than keyed by the name itself: the model often
    # normalizes spacing/punctuation when echoing a name back as a JSON
    # key, which made the exact-name lookup miss and fall back to one
    # extra API call per mismatched dish.
    names_block = "\n".join(f"{i}. {name}" for i, name in enumerate(dish_names, start=1))
    prompt = batch_dish_prompt.format(
        source_lang=name_for(source_lang),
        target_lang=name_for(target_lang),
        glossary_block=glossary_block,
        names_block=names_block,
    )

    try:
        res = chat_with_retry(model="command-a-translate", messages=[{"role": "user", "content": prompt}])
        raw_text = res.message.content[0].text
        match = re.search(r"\{.*\}", raw_text, re.DOTALL)
        if match is None:
            raise ValueError("no JSON object found in response")
        translations = json.loads(match.group(0))
        if not isinstance(translations, dict):
            raise ValueError("response was not a JSON object")
    except Exception:
        # This chunk's batched call failed to parse (or hit a hard error
        # like TOO_MANY_TOKENS even at the smaller chunk size) -- fall
        # back to one call per dish for just this chunk, rather than
        # losing this chunk's dishes or the whole menu's.
        return {name: _translate_speech_cohere(name, source_lang, target_lang, context) for name in dish_names}

    # Any dish the model didn't return a translation for (a partial/odd
    # response) falls back to its own individual call, rather than
    # silently showing nothing for that one dish.
    result = {}
    for i, name in enumerate(dish_names, start=1):
        value = translations.get(str(i))
        if isinstance(value, str) and value.strip():
            result[name] = value.strip()
        else:
            result[name] = _translate_speech_cohere(name, source_lang, target_lang, context)

    return result


batch_segments_prompt = """Translate each numbered text block below from {source_lang} into {target_lang}. The blocks were read from the same photo, so use them as context for each other, but translate each block separately.
{context_line}
{glossary_block}Respond with ONLY a JSON object, no other text, mapping each block's NUMBER to an object with its translation and any brief translator's note (empty string if none):
{{
  "1": {{"translation": "<translation of block 1>", "notes": "<note or empty string>"}},
  "2": {{"translation": "<translation of block 2>", "notes": "<note or empty string>"}}
}}

Blocks:
{blocks}
"""


def translate_segments_batch(
    texts: list[str],
    source_lang: str,
    target_lang: str,
    context: str = "General",
) -> list[tuple[str, str]]:
    """Translates several separate text blocks (e.g. regions picked from a
    photo) with one call per chunk, returning [(translation, notes), ...]
    in the same order as texts. A block missing from the model's reply --
    or a whole chunk whose reply can't be parsed -- falls back to the full
    per-block translate_adaptive() path for just those blocks.
    """
    chunks = list(_chunked(texts, BATCH_CHUNK_SIZE))
    parts = _map_chunks(lambda c: _translate_segment_chunk(c, source_lang, target_lang, context), chunks)
    return [pair for part in parts for pair in part]


def _translate_one_segment(text: str, source_lang: str, target_lang: str, context: str) -> tuple[str, str]:
    from functions.textFormatter import parse_translation_response

    return parse_translation_response(translate_adaptive(text, source_lang, target_lang, context=context))


def _translate_segment_chunk(
    texts: list[str],
    source_lang: str,
    target_lang: str,
    context: str,
) -> list[tuple[str, str]]:
    joined = "\n".join(texts)
    glossary_block = build_glossary_instruction(
        find_matches(joined, source_lang, target_lang, context),
        find_hints(joined, source_lang, target_lang, context), name_for(target_lang))
    prompt = batch_segments_prompt.format(
        source_lang=name_for(source_lang),
        target_lang=name_for(target_lang),
        context_line="" if context == "General" else f"SETTING: {context}\n",
        glossary_block=glossary_block,
        blocks="\n\n".join(f"[{i}]\n{t}" for i, t in enumerate(texts, start=1)),
    )

    try:
        res = chat_with_retry(model="command-a-translate", messages=[{"role": "user", "content": prompt}])
        match = re.search(r"\{.*\}", res.message.content[0].text, re.DOTALL)
        if match is None:
            raise ValueError("no JSON object found in response")
        parsed = json.loads(match.group(0))
        if not isinstance(parsed, dict):
            raise ValueError("response was not a JSON object")
    except Exception:
        return [_translate_one_segment(t, source_lang, target_lang, context) for t in texts]

    out = []
    for i, text in enumerate(texts, start=1):
        item = parsed.get(str(i))
        if isinstance(item, dict) and isinstance(item.get("translation"), str) and item["translation"].strip():
            notes = item.get("notes") if isinstance(item.get("notes"), str) else ""
            out.append((item["translation"].strip(), notes.strip()))
        elif isinstance(item, str) and item.strip():
            out.append((item.strip(), ""))
        else:
            out.append(_translate_one_segment(text, source_lang, target_lang, context))
    return out
