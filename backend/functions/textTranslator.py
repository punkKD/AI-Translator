from functions.cohereCall import *
from functions.languages import name_for, code_for, normalise_code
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

CONTEXT OF THE PIECE: {context}

TEXT TO TRANSLATE:{text}

Things to note: 
if a year is mentioned, translate it into the English format (e.g., 23년 → 2023).
Output the nuanced translation under the exact heading "**Translation:**", and any necessary translator's notes under their own exact heading "**Translator's Notes:**" -- both headings are required, even when there are no notes to add (in that case, write "None" under the notes heading rather than omitting it). Never append notes as plain text directly after the translation with no heading of their own.
Do not include any other headings or anything in this prompt in your final translation. 
if the input text is structured, segment it into paragraphs or bullet points in the translation to preserve the original structure.   
"""



def translate_adaptive(text: str, source_lang: str, target_lang: str, context: str = "General"):
    # Prompts read better with full names ("Korean") than codes ("ko").
    direct_prompt = metadata_prompt.format(
        source_lang=name_for(source_lang),
        target_lang=name_for(target_lang),
        context=context,
        text=text,
    )
    direct_res = co.chat(model="command-a-translate", messages=[{"role": "user", "content": direct_prompt}])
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
    hangul = cjk = latin = 0
    for ch in text:
        code = ord(ch)
        if 0xAC00 <= code <= 0xD7A3 or 0x1100 <= code <= 0x11FF or 0x3130 <= code <= 0x318F:
            hangul += 1
        elif 0x4E00 <= code <= 0x9FFF or 0x3400 <= code <= 0x4DBF:
            cjk += 1
        elif ch.isascii() and ch.isalpha():
            latin += 1

    total = hangul + cjk + latin
    if total == 0:
        return None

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
    """
    from langdetect import DetectorFactory, detect_langs

    # Without a fixed seed langdetect is non-deterministic on short strings.
    DetectorFactory.seed = 0

    stripped = (text or "").strip()
    if not stripped:
        return []

    try:
        results = detect_langs(stripped)  # already sorted, most likely first
        return [(normalise_code(r.lang), float(r.prob)) for r in results[:top_n]]
    except Exception:
        # Very short or mixed-script input can defeat langdetect. Before
        # spending an API call on it, try the free script-based guess --
        # this alone resolves the large majority of this app's real short-
        # phrase inputs at zero cost. Only genuinely ambiguous text falls
        # through to the LLM.
        guess = _script_based_guess(stripped)
        if guess is not None:
            return [guess]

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
        response = co.chat(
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
{context_line}Reply with the translation ONLY: no preamble, no headings, no notes, no quotation marks.

SENTENCE: {text}"""


def translate_speech(
    text: str,
    source_lang: str,
    target_lang: str,
    context: str = "General",
) -> str:
    """Fast, notes-free translation of a single spoken utterance.

    `context` is the conversation setting ("Office", "Restaurant", a custom
    description, etc). "General" is omitted from the prompt entirely so the
    model isn't nudged toward a specific register when none was requested.
    """
    context_line = "" if context == "General" else f"SETTING: {context}\n"

    prompt = speech_prompt.format(
        source_lang=name_for(source_lang),
        target_lang=name_for(target_lang),
        context_line=context_line,
        text=text,
    )
    res = co.chat(model="command-a-translate", messages=[{"role": "user", "content": prompt}])
    return res.message.content[0].text.strip().strip('"')
