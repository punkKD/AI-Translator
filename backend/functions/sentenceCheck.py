"""Check my sentence: for someone who speaks the language a bit and wrote
the sentence themselves.

Instead of translating, this returns the most natural way to say what
they meant -- changing as little as needed -- plus what their original
actually sounds like to a native speaker, the politeness level, each
change with a one-line reason, and a couple of alternatives.

Gaps are allowed: a word they don't know can be written in another
language, ideally in [brackets] ("이거 [gluten-free]예요?"), and it is
filled in with the right local word.
"""

import json
import os
import re

from functions.cohereCall import chat_with_retry
from functions.languages import name_for

# A general model, not the translate one: this is explaining and judging,
# not translating.
CHECK_MODEL = os.getenv("CHECK_MODEL", "command-a-03-2025")
MAX_CHECK_CHARS = 1200

VERDICTS = ("natural", "understandable", "wrong")

REGISTER_WANTED = {
    "formal": "The learner wants a POLITE/FORMAL register (e.g. Korean 존댓말 해요체/합니다체, French vous). Make the corrected sentence polite even if the original was casual, and list that as a change.",
    "casual": "The learner wants a CASUAL register (e.g. Korean 반말, French tu), for friends. Make the corrected sentence casual even if the original was polite, and list that as a change.",
}

check_prompt = """You are a friendly native {lang} speaker helping a traveller who speaks some {lang}. They wrote the sentence below themselves and want to know if it's right before they say or send it.

Setting: {context}
{register_line}
Their sentence:
\"\"\"{text}\"\"\"

Rules:
- Work out what they MEAN, then give the most natural way a native speaker would say exactly that in {lang}.
- Change as little as necessary. If it is already natural, "corrected" is their sentence unchanged and "changes" is empty. Never rewrite a correct sentence just for style.
- Words written in another language (often in [brackets]) are gaps they didn't know: fill them with the natural {lang} word and list each as a change.
- Keep proper names, numbers and prices as written.
- All explanations are in {explain}, short and plain -- no grammar jargon unless it helps (a term like 해요체 in brackets is fine).

Respond with ONLY a JSON object, no other text:
{{
  "verdict": "<natural | understandable | wrong> -- natural: a native would say it this way; understandable: the meaning gets across but it sounds off; wrong: likely misunderstood, or says something different",
  "corrected": "<the natural {lang} sentence>",
  "meaning": "<in {explain}: what their ORIGINAL sentence actually says to a native speaker -- literal if it is off, so they can see the problem>",
  "register": "<in {explain}: how polite the corrected sentence is and who it suits, e.g. 'Polite (해요체) -- right for shop staff and strangers'>",
  "changes": [
    {{"from": "<part of their sentence>", "to": "<what it became>", "why": "<in {explain}, one short sentence>"}}
  ],
  "alternatives": [
    {{"text": "<another natural way to say it in {lang}>", "note": "<in {explain}: when you'd use this one, e.g. more casual, shorter>"}}
  ]
}}
Give at most 2 alternatives, and only ones that are genuinely different."""


class CheckError(Exception):
    pass


def check_sentence(text: str, lang: str, explain_lang: str = "en", context: str = "General",
                   formality: str | None = None) -> dict:
    text = (text or "").strip()
    if not text:
        raise CheckError("Write a sentence to check.")
    if len(text) > MAX_CHECK_CHARS:
        raise CheckError(f"That's a bit long to check -- keep it under {MAX_CHECK_CHARS} characters.")

    prompt = check_prompt.format(
        lang=name_for(lang),
        explain=name_for(explain_lang),
        context=context or "General",
        register_line=REGISTER_WANTED.get(formality or "", "") + ("\n" if formality in REGISTER_WANTED else ""),
        text=text.replace('"""', '"'),
    )
    response = chat_with_retry(model=CHECK_MODEL, messages=[{"role": "user", "content": prompt}])
    return parse_check_response(response.message.content[0].text, text)


def parse_check_response(raw: str, original: str) -> dict:
    match = re.search(r"\{.*\}", raw or "", re.DOTALL)
    if not match:
        raise CheckError("The checker gave an unreadable answer. Try again.")
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError as e:
        raise CheckError("The checker gave an unreadable answer. Try again.") from e

    def text_of(value) -> str:
        return str(value or "").strip()

    corrected = text_of(data.get("corrected")) or original
    changes = [
        {"from": text_of(c.get("from")), "to": text_of(c.get("to")), "why": text_of(c.get("why"))}
        for c in data.get("changes") or [] if isinstance(c, dict) and (c.get("from") or c.get("to"))
    ]
    alternatives = [
        {"text": text_of(a.get("text")), "note": text_of(a.get("note"))}
        for a in data.get("alternatives") or []
        if isinstance(a, dict) and text_of(a.get("text")) and text_of(a.get("text")) != corrected
    ][:2]

    verdict = text_of(data.get("verdict")).lower()
    if verdict not in VERDICTS:
        verdict = "natural" if corrected == original else "understandable"
    # Trust the text over the label: unchanged text can't be "wrong", and
    # a changed sentence isn't "natural" as written.
    if corrected == original and not changes:
        verdict = "natural"
    elif verdict == "natural" and corrected != original:
        verdict = "understandable"

    return {
        "verdict": verdict,
        "corrected": corrected,
        "meaning": text_of(data.get("meaning")),
        "register": text_of(data.get("register")),
        "changes": changes,
        "alternatives": alternatives,
    }
