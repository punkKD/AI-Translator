"""Classifies and structurally extracts content from a scanned image.

Replaces the earlier flat "read the relevant text and translate it"
approach with a single vision call that returns structured JSON: what KIND
of image this is (menu, restaurant, landmark, sign, product, transit,
document, general), plus category-specific fields -- a full dish list with
prices for a menu, a visible place name for a restaurant/landmark, or just
the relevant text for everything else.

Structured JSON output rather than a free-text format with header markers
is a deliberate choice given this project's own history: textFormatter.py's
parse_translation_response() had a real bug where the model didn't reliably
follow a text-based "**Header:**" convention, letting translator's notes
leak into the translation. Asking for JSON directly and parsing it removes
that whole class of failure mode.

local_ocr_text, when available (see imageOcr.py), is included in the
prompt alongside the image itself -- feeding the model text it can read
with certainty, rather than relying entirely on its own visual reading,
measurably helps on dense small text (a menu full of prices) even though
the model is also looking at the actual image.
"""

import json
import re

from functions.cohereCall import *

CATEGORIES = ("menu", "restaurant", "landmark", "sign", "product", "transit", "document", "general")

structured_prompt = """Analyze this image and respond with ONLY a single JSON object, no other text before or after it.

CRITICAL: Only extract text that is ACTUALLY VISIBLE and CLEARLY READABLE in the image. Never invent, guess, or hallucinate plausible-sounding content that isn't genuinely there -- if the text is too small, blurry, at an angle, or otherwise unclear to read with confidence, extract only the portions you CAN clearly make out (even if that's partial or short), and reflect that uncertainty honestly in the confidence score rather than fabricating a complete, polished answer. A short, honest partial transcription is always better than a complete but invented one.

{ocr_hint}Context provided by the user (may be empty/unreliable -- verify against what you actually see):
- Expected content type: {image_context}
- Country/region: {image_location}
- Purpose: {image_purpose}

Classify the image into EXACTLY ONE of these categories: {categories}

Respond with this exact JSON shape:
{{
  "category": "<one of the categories above>",
  "confidence": <float 0.0-1.0, your genuine confidence in this classification>,
  "visible_name": "<any restaurant, shop, or landmark name visible in the image, exactly as written -- empty string if none>",
  "country": "<the country this photo was most likely taken in, judged from what is visible (language and script, currency, addresses, phone numbers, brands) -- English country name, empty string if you can't tell>",
  "dishes": [
    {{"original_name": "<exact text as printed>", "price": "<numeric price as printed, or empty string>", "currency": "<ISO 4217 code (e.g. JPY, KRW, CNY) if you can tell which currency it is, otherwise the symbol exactly as printed, or empty string>", "description": "<any description text, or empty string>", "section": "<menu section if visible, e.g. Appetizers, or empty string>", "dietary_tag": "<one short tag if clearly determinable from the menu text itself, e.g. Vegan, Vegetarian, Contains pork, Contains shellfish, Gluten-free -- empty string if not stated or not clearly inferable. Never guess at an allergen that isn't actually indicated.>"}}
  ],
  "extracted_text": "<the relevant text for a non-menu image -- empty string when category is \\"menu\\">"
}}

"dishes" should be an empty array [] for every category except "menu". Extract EVERY dish visible on a menu, not just one or two examples.
Do not translate anything -- extract text in its ORIGINAL source language exactly as printed.
"""


def _build_ocr_hint(local_ocr_text: str | None) -> str:
    if not local_ocr_text or not local_ocr_text.strip():
        return ""
    return (
        "Text already extracted locally via OCR (use this for accuracy on small/dense "
        f"text, but still look at the actual image for layout, prices, and anything OCR missed):\n"
        f"{local_ocr_text}\n\n"
    )


def analyze_image(
    image_url: str,
    # "high" is deliberate, not Cohere's own default -- confirmed via
    # Cohere's own docs that "low" resizes the image to fit within
    # 512x512px REGARDLESS of the original resolution, and their own docs
    # explicitly warn this "may result in poorer performance". Found via
    # a real production failure, not assumed in advance: a dense,
    # multi-paragraph photo (small Hangul text on a textured background)
    # produced a confidently-stated, completely fabricated "document"
    # about an unrelated Seoul education scandal -- consistent with the
    # model being unable to actually read text compressed down to 512px
    # and filling in plausible-sounding content instead of admitting it
    # couldn't read it. "high" costs more tokens per call, which matters
    # given the trial-key rate-limit work done earlier in this project --
    # but a wrong, fabricated answer is a worse outcome than a slower,
    # more expensive correct one for an app whose entire purpose is
    # reading text accurately.
    image_detail: str = "high",
    image_context: str = "General",
    image_location: str = "Unknown",
    image_purpose: str = "General",
    local_ocr_text: str | None = None,
) -> dict:
    """Returns the parsed structured result as a dict. Never raises on a
    malformed model response -- falls back to category "general" with
    whatever raw text the model produced, so a JSON-formatting slip never
    breaks the whole request the way an unparseable response otherwise
    would.
    """
    prompt = structured_prompt.format(
        ocr_hint=_build_ocr_hint(local_ocr_text),
        image_context=image_context,
        image_location=image_location,
        image_purpose=image_purpose,
        categories=", ".join(CATEGORIES),
    )

    content = [
        {"type": "text", "text": prompt},
        {"type": "image_url", "image_url": {"url": image_url, "detail": image_detail}},
    ]

    response = chat_with_retry(model="command-a-vision-07-2025", messages=[{"role": "user", "content": content}])
    raw_text = response.message.content[0].text

    return _parse_structured_response(raw_text)


def _parse_structured_response(raw_text: str) -> dict:
    """Extracts the JSON object from the model's reply and validates its
    shape. Falls back to a safe "general" category result -- treating the
    whole raw reply as extracted_text -- if parsing fails for any reason,
    rather than raising and losing the request entirely.
    """
    match = re.search(r"\{.*\}", raw_text, re.DOTALL)
    if match is None:
        return _fallback_result(raw_text)

    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        return _fallback_result(raw_text)

    category = data.get("category", "general")
    if category not in CATEGORIES:
        category = "general"

    return {
        "category": category,
        "confidence": float(data.get("confidence", 0.0) or 0.0),
        "visible_name": data.get("visible_name", "") or "",
        "country": str(data.get("country", "") or "").strip(),
        "dishes": data.get("dishes", []) or [],
        "extracted_text": data.get("extracted_text", "") or "",
    }


def _fallback_result(raw_text: str) -> dict:
    return {
        "category": "general",
        "confidence": 0.0,
        "visible_name": "",
        "country": "",
        "dishes": [],
        "extracted_text": raw_text.strip(),
    }
