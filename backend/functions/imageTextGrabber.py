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
import unicodedata

from functions.cohereCall import *

CATEGORIES = ("menu", "restaurant", "landmark", "sign", "product", "transit", "document", "general")

# Words that often mark a set meal, what comes with it, or a choice. A hint
# for the vision model, never proof: "セット +300円" is an optional extra.
SET_WORDS = {
    "set": ("定食", "セット", "정식", "세트", "套餐"),
    "includes": ("付き", "포함", "包含", "附送", "附赠", "附贈"),
    "choice": ("選べる", "택1", "任选", "任選"),
}
# English needs whole words, or "sunset" would count as a set.
_ENGLISH_SET_WORDS = {
    "set": re.compile(r"\b(?:set|combo)\b", re.IGNORECASE),
    "includes": re.compile(r"\b(?:includes|comes with|served with)\b", re.IGNORECASE),
    "choice": re.compile(r"\bchoice of\b", re.IGNORECASE),
}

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
    {{"original_name": "<exact text as printed>", "price": "<numeric price as printed, or empty string>", "currency": "<ISO 4217 code (e.g. JPY, KRW, CNY) if you can tell which currency it is, otherwise the symbol exactly as printed, or empty string>", "description": "<any description text, or empty string>", "section": "<menu section if visible, e.g. Appetizers, or empty string>", "dietary_tag": "<one short tag if clearly determinable from the menu text itself, e.g. Vegan, Vegetarian, Contains pork, Contains shellfish, Gluten-free -- empty string if not stated or not clearly inferable. Never guess at an allergen that isn't actually indicated.>",
      "is_set": <true or false>, "set_items": [{{"name": "<exact text as printed>", "quantity": "<as printed, or empty string>"}}], "price_options": [{{"label": "<size or portion as printed>", "price": "<numeric price as printed>"}}]}}
  ],
  "extracted_text": "<the relevant text for a non-menu image -- empty string when category is \\"menu\\">"
}}

"dishes" should be an empty array [] for every category except "menu". Extract EVERY dish visible on a menu, not just one or two examples.

Sets and sizes -- "is_set", "set_items" and "price_options" are optional. LEAVE A FIELD OUT of a dish whenever the menu doesn't state it; never fill it from general knowledge of the dish:
- "is_set": true only if the menu presents the dish as a set, false only if the menu says it is sold on its own (e.g. 単品, 단품, 单点, a la carte).
- "set_items": only what the menu prints as included with that dish. Keep a choice such as "soup or salad" as one item. Apply a note like "all sets include rice" only to the dishes it covers.
- "price_options": only when one dish is printed with several sizes or portions, in printed order. List the dish once, not once per size, and put the first of these prices in "price".
- An optional extra charge (e.g. "セット +300円") is not a set, an included item or a size: copy it into "description" as printed.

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


def find_set_words(text: str | None) -> dict[str, list[str]]:
    """Which SET_WORDS are printed in the text: {"set": ["定食"], ...}, only
    for the kinds found. Whitespace is ignored for CJK words, because
    googleVision.py puts spaces between the pieces it reads ("定 食")."""
    normal = unicodedata.normalize("NFKC", text or "")
    joined = re.sub(r"\s+", "", normal)
    found: dict[str, list[str]] = {}
    for kind, words in SET_WORDS.items():
        hits = [w for w in words if w in joined]
        english = _ENGLISH_SET_WORDS[kind].search(normal)
        if english:
            hits.append(english.group(0).lower())
        if hits:
            found[kind] = hits
    return found


def _build_set_hint(local_ocr_text: str | None) -> str:
    words = [w for hits in find_set_words(local_ocr_text).values() for w in hits]
    if not words:
        return ""
    return (
        f"Words that often go with set meals appear on this photo: {', '.join(words)}. "
        "Check what each one applies to; on its own it doesn't prove a dish is a set.\n\n"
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
        ocr_hint=_build_ocr_hint(local_ocr_text) + _build_set_hint(local_ocr_text),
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


# "1,200", "1 200", "12.50" -- one printed price.
_PRICE = r"(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d{1,3}(?: \d{3})+|\d+(?:[.,]\d+)?)(?!\d)"
_SEVERAL_PRICES_RE = re.compile(rf"{_PRICE}(?:(?:\s*/\s*|\s+){_PRICE})+")
_CURRENCY_SIGNS_RE = re.compile(r"[¥￥₩$€£円원元]")


def _split_prices(price: str) -> list[str]:
    """"980/1280" and "980 1280" -> two prices. Anything that isn't purely
    a list of prices ("2 pcs 9.00") comes back whole, as printed."""
    bare = _CURRENCY_SIGNS_RE.sub("", price).strip()
    if re.fullmatch(_PRICE, bare) or not _SEVERAL_PRICES_RE.fullmatch(bare):
        return [price]
    return re.findall(_PRICE, bare)


def _text(value) -> str:
    """Model output as text; anything that isn't text or a number is ''."""
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        return ""
    return str(value).strip()


def _clean_dish(dish: dict) -> dict:
    """Checks the optional set and size fields of one dish. Always returns
    is_set (True, False, or None for "not stated"), set_items, set_words
    and price_options; whatever is missing or malformed ends up as not stated."""
    dish = dict(dish)
    description = _text(dish.get("description"))

    set_items = []
    raw_items = dish.get("set_items")
    for item in raw_items if isinstance(raw_items, list) else []:
        name = _text(item.get("name") if isinstance(item, dict) else item)
        if name:
            quantity = _text(item.get("quantity")) if isinstance(item, dict) else ""
            set_items.append({"name": name, "quantity": quantity})

    options = []
    raw_options = dish.get("price_options")
    for option in raw_options if isinstance(raw_options, list) else []:
        if not isinstance(option, dict):
            continue
        label, price = _text(option.get("label")), _text(option.get("price"))
        if not re.search(r"\d", price):
            continue
        if price.startswith(("+", "＋")):
            # An optional extra, not a size: keep it readable as printed.
            if price not in description:
                description = f"{description} {label} {price}".strip()
            continue
        options.extend({"label": label, "price": p} for p in _split_prices(price))

    price = _text(dish.get("price"))
    printed = _split_prices(price)
    if len(printed) > 1:
        sign = _CURRENCY_SIGNS_RE.search(price)
        if sign and not _text(dish.get("currency")):
            dish["currency"] = sign.group(0)
        if not options:
            options = [{"label": "", "price": p} for p in printed]  # sizes not stated
        price = options[0]["price"]
    elif options:
        digits = lambda p: re.sub(r"\D", "", p)  # noqa: E731
        if not price:
            price = options[0]["price"]
        elif digits(price) not in [digits(o["price"]) for o in options]:
            options.insert(0, {"label": "", "price": price})
    if len(options) == 1 and not options[0]["label"]:
        options = []  # just the ordinary price again

    is_set = dish.get("is_set")
    if isinstance(is_set, str):
        is_set = {"true": True, "false": False}.get(is_set.strip().lower())
    if not isinstance(is_set, bool):
        is_set = None
    # Set words printed with this dish, leaving out optional extras such as
    # "セット +300円".
    printed_text = "\n".join([_text(dish.get("original_name")), _text(dish.get("section")), description])
    printed_text = re.sub(r"\S+\s*[+＋]\s*[¥￥₩$€£]?\s*\d\S*", " ", printed_text)
    set_words = find_set_words(printed_text).get("set", [])
    if is_set and not set_items and not set_words:
        is_set = None  # "yes" needs something printed behind it

    dish.update(
        description=description, price=price, is_set=is_set, set_items=set_items,
        set_words=set_words, price_options=options,
    )
    return dish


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

    dishes = data.get("dishes")
    return {
        "category": category,
        "confidence": float(data.get("confidence", 0.0) or 0.0),
        "visible_name": data.get("visible_name", "") or "",
        "country": str(data.get("country", "") or "").strip(),
        "dishes": [_clean_dish(d) for d in dishes if isinstance(d, dict)] if isinstance(dishes, list) else [],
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
