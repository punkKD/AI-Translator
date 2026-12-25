import os
from contextlib import asynccontextmanager
from typing import Optional, Union

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from functions.textTranslator import *
from functions.imageTextGrabber import *
from functions.textFormatter import *
from functions.realtimeSocket import router as realtime_router
from functions.historyRoutes import router as history_router
from functions.glossaryRoutes import router as glossary_router
from functions.storage import record_translation
from functions.translationMemory import get_memory, apply_paragraph_consistency
from functions.glossary import find_matches, exact_match as glossary_exact_match
from functions import examples as example_index
from functions.imageOcr import extract_text_local
from functions.googleVision import detect_text_regions, extract_full_text
from functions.dishStore import (
    get_cached_dish, cache_dish, get_cached_place, cache_place,
    normalize_course, extract_dietary_tags, classify_food_type, list_all_dishes, COURSES,
    clear_dish_cache,
)
from functions import enrichment, deeplClient
from functions import sentenceCheck as sentence_check
from functions import wordLookup as word_lookup
from functions.rateLimit import RateLimitMiddleware
from functions.originCheck import OriginCheckMiddleware, allowed_origins
from functions import retention, backup
from functions.friendlyErrors import friendly_http_error
from functions.settingNames import SettingName, OptionalSettingName, canonical_setting, is_setting_name
import base64
import tempfile
import cohere


@asynccontextmanager
async def lifespan(app: FastAPI):
    import asyncio

    # Preload Whisper so the first spoken utterance isn't slow. Set
    # WHISPER_PRELOAD=0 to skip this and load lazily instead.
    if os.getenv("WHISPER_PRELOAD", "1") == "1":
        from functions.speechToText import warm_up

        await asyncio.to_thread(warm_up)
    # Deletes history older than HISTORY_KEEP_DAYS (functions/retention.py).
    sweeper = asyncio.create_task(retention.sweep_forever())
    # A daily snapshot of data/ (functions/backup.py).
    backups = asyncio.create_task(backup.backup_forever())
    yield
    sweeper.cancel()
    backups.cancel()


app = FastAPI(title="KD Translate APP", lifespan=lifespan)

# The app's pages and API share one address, so no other website needs to
# call the API. ALLOWED_ORIGINS lists any that should (a frontend hosted
# elsewhere); only then are cross-site browser calls permitted at all.
if allowed_origins():
    app.add_middleware(
        CORSMiddleware,
        allow_origins=sorted(allowed_origins()),
        allow_methods=["*"],
        allow_headers=["*"],
    )
# Limits per visitor on the calls that cost money (see functions/rateLimit.py).
app.add_middleware(RateLimitMiddleware)
# Added last, so it runs first: refuses calls made from other websites.
app.add_middleware(OriginCheckMiddleware)

# WebSocket route for real-time interpretation: /translate/realtime
app.include_router(realtime_router)
app.include_router(history_router)
app.include_router(glossary_router)

class TextTranslateRequest(BaseModel):
    source_text: str
    source_lang: Optional[str] = "auto"
    target_lang: str = "English"
    # Conversation/document setting: "Office", "Restaurant", a custom
    # free-text description, or "General" to let the model decide.
    context: OptionalSettingName = "General"
    # Set by useDictation.js's final translate() call after the mic stops --
    # the id the /translate/realtime socket handed back once it finished
    # writing that dictation's audio to disk. Links this text translation
    # to a playable recording in the Text History page.
    audio_id: Optional[str] = None
    # Persistent per-browser identifier (useDeviceId.js), used only to scope
    # what the History pages show this device -- not used for translation,
    # memory, or alignment, which all keep operating across every device.
    device_id: Optional[str] = None
    # True for the dictation view's periodic 10-second re-translate while
    # the mic is still open. A preview is translated normally but NOT
    # written to history or translation memory -- otherwise every partial
    # sentence became its own History entry and a memory fragment.
    preview: bool = False
    # "full": the nuanced prompt with translator's notes (Text screen).
    # "fast": DeepL first, short Cohere prompt as fallback, no notes --
    # conversation mode and the back-translation check, where a second of
    # latency matters more than notes.
    mode: str = "full"
    # "auto" follows the source's register; "formal"/"casual" force one.
    formality: str = "auto"


class GlossaryTermUsed(BaseModel):
    id: Optional[str] = None
    term: str
    translation: str
    scope: str = "public"


class TextTranslateResponse(BaseModel):
    detected_lang: str
    # Optional: a detector that cannot report a confidence returns None
    # rather than raising a pydantic ValidationError.
    confidence: Optional[float] = None
    # Ranked alternatives, most likely first (includes the top pick that's
    # also duplicated in detected_lang/confidence above, so the frontend can
    # render "Detected: X · also considered: Y, Z" from one list without
    # special-casing the first entry).
    detected_lang_candidates: list = []
    translator_notes: str = ""
    translated_text: str
    # True when this came from the translation memory rather than a fresh
    # API call -- lets the UI show "from your history" if you want to.
    from_memory: bool = False
    # True when the whole input was a glossary term, answered without AI.
    from_glossary: bool = False
    # True when the user has confirmed/corrected THIS result's record.
    # Always False for a fresh result; kept for the frontend's toggle state.
    verified: bool = False
    # True when the memory entry this came from was user-verified.
    from_verified_memory: bool = False
    # History record for this result -- what the Correct/Edit buttons
    # update. None for previews, which aren't saved.
    record_id: Optional[str] = None
    # How many similar past translations were shown to the AI as examples.
    examples_used: int = 0
    # Glossary rules that applied -- the UI highlights these in the result.
    glossary_terms: list[GlossaryTermUsed] = []


class ImageTranslateRequest(BaseModel):
    image_base64: str  # raw base64 image bytes, no "data:image/..." prefix
    # What KIND of image this is expected to be (menu, restaurant, sign,
    # etc.) -- a hint for the vision classification step only. Deliberately
    # SEPARATE from `context` below: these answer two different questions
    # ("what am I looking at" vs. "what register/glossary rules should
    # translation use"), and conflating them into one field meant a user
    # could never say "this is a menu, AND use my own glossary terms" at
    # the same time -- selecting one silently overwrote the other.
    image_context: str = "General"
    image_location: str = "Unknown"
    image_purpose: str = "General"
    target_lang: str = "English"
    # The translation "setting" -- same concept as TextTranslateRequest's
    # context and RealtimeView's SettingSelect: General/Office/Sermon/a
    # custom free-text value/etc. Drives glossary scoping (find_matches())
    # and translation-memory/history scoping, same as everywhere else in
    # the app. Typing a custom value here (e.g. "myorg") is how a glossary
    # entry scoped to that context gets applied to image-scanned content.
    context: SettingName = "General"
    # For the places lookup (restaurant/landmark categories) -- both
    # optional. country alone still lets a search happen (just less
    # precisely) if location sharing was declined.
    country: str = ""
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    # Only converts a menu's prices when given -- with no home currency
    # set, prices are shown exactly as printed and nothing is converted.
    home_currency: Optional[str] = None
    device_id: Optional[str] = None


class SetItem(BaseModel):
    original_name: str
    translated_name: str  # same as original_name when it couldn't be translated
    quantity: str = ""  # as printed; "" = not stated


class PriceOption(BaseModel):
    label: str = ""  # size or portion as printed; "" = not stated
    translated_label: str = ""
    price: str
    amount: Optional[float] = None  # in the dish's currency_code


class DishResult(BaseModel):
    original_name: str
    translated_name: str
    price: str
    currency: str
    converted_price: Optional[float] = None
    # Machine-readable price, so the phone can convert to whatever home
    # currency is picked without another scan: "9,000" + "원" -> 9000, KRW.
    amount: Optional[float] = None
    currency_code: Optional[str] = None
    description: str
    section: str
    # Normalized meal-course category (Starters/Soups/.../Mains, etc.) --
    # computed via normalize_course() and already used to group the
    # PERMANENT dish archive (see BrowsedDish below), but was never
    # actually included in this LIVE per-scan response. That gap is why
    # a menu with no clear Cohere-detected section headers -- like a
    # dense menu with no section labels at all -- had nothing to group by
    # except the empty raw `section` field, and fell entirely into a
    # single "Other" bucket on the frontend instead of the more useful
    # Mains/Soups/etc. buckets this field was built to provide.
    course: str = "Others"
    # A coarse ingredient/dish-type category (fish, beef, pork, soup,
    # vegetable, etc.) for when no real photo could be found -- lets the
    # frontend show a meaningful fallback icon+label instead of just the
    # dish's own first character blown up large, which conveys nothing
    # to someone who can't read the source script.
    food_type: str = "unknown"
    dietary_tag: str = ""
    photo_url: Optional[str] = None
    # True when this dish's translation call ultimately failed (e.g. a
    # trial-key rate limit exhausted mid-scan) and translated_name is
    # just a fallback copy of original_name -- lets the frontend show a
    # "try again" cue on just this one dish rather than presenting a
    # failed translation as if it succeeded.
    translation_failed: bool = False
    # Only what the menu prints. is_set None = the menu doesn't say. With
    # several sizes, price/amount above hold the first printed one.
    is_set: Optional[bool] = None
    set_items: list[SetItem] = []
    # Set words printed with this dish ("定食"): with is_set None, the app
    # shows them when asking the user.
    set_words: list[str] = []
    price_options: list[PriceOption] = []


class PlaceResult(BaseModel):
    found: bool
    matched_name: Optional[str] = None
    matched_address: Optional[str] = None


class ImageTranslateResponse(BaseModel):
    category: str
    confidence: float
    detected_lang: str
    dishes: list[DishResult] = []
    place: Optional[PlaceResult] = None
    # True when category is restaurant/landmark and EITHER the place
    # lookup found nothing OR confidence was too low to trust searching
    # with -- the frontend's cue to show the "no such location found"
    # tooltip instead of a place result.
    show_not_found_tooltip: bool = False
    extracted_text: str = ""
    translated_text: str = ""
    # Where the photo was most likely taken, as judged by the vision model
    # from what's visible -- or the country the user gave, if any.
    country: str = ""


@app.post("/translate/text", response_model=TextTranslateResponse)
def translate_text(req: TextTranslateRequest)-> TextTranslateResponse:
    """Answers from the cheapest trustworthy source first, in this order:

      1. Glossary -- the whole input is one glossary term: its forced
         translation IS the answer. No AI call.
      2. Translation memory -- a previous translation of this (or a safely
         near-identical) text for this language pair + setting, preferring
         ones the user verified. No AI call.
      3. AI (translate_adaptive) -- only when neither knows the answer.

    Every non-preview result is written to history and its record id
    returned, so the user can verify or correct it (PATCH
    /translate/history/text/{id}); verified entries are what step 2 prefers.
    """
    if not req.source_text.strip():
        raise HTTPException(status_code=400, detail="Text cannot be empty")

    try:
        if req.source_lang and req.source_lang != "auto":
            # The user picked the source language explicitly -- use it.
            # Detection used to run regardless, silently overriding the
            # choice (the realtime socket already respected it).
            source_lang, confidence = req.source_lang, None
            candidate_payload = []
        else:
            candidates = detect_languages(req.source_text, top_n=3)
            source_lang, confidence = candidates[0] if candidates else ("unknown", 0.0)
            candidate_payload = [{"lang": lang, "confidence": conf} for lang, conf in candidates]

        formality = req.formality if req.formality in ("formal", "casual") else None
        fast = req.mode == "fast"
        glossary_matches = find_matches(req.source_text, source_lang, req.target_lang, req.context)
        glossary_terms = [
            GlossaryTermUsed(id=m.get("id"), term=m["term"], translation=m["forced_translation"], scope=m.get("scope", "public"))
            for m in glossary_matches
        ]

        def respond(translated_text: str, translator_notes: str = "", *, record: Optional[dict] = None,
                    from_memory: bool = False, from_glossary: bool = False, from_verified_memory: bool = False,
                    examples_used: int = 0):
            return TextTranslateResponse(
                examples_used=examples_used,
                glossary_terms=glossary_terms,
                detected_lang=source_lang,
                confidence=confidence,
                detected_lang_candidates=candidate_payload,
                translator_notes=translator_notes,
                translated_text=translated_text,
                from_memory=from_memory,
                from_glossary=from_glossary,
                from_verified_memory=from_verified_memory,
                record_id=record["id"] if record else None,
            )

        def save(translated_text: str, translator_notes: str = "", **flags) -> Optional[dict]:
            if req.preview:
                return None  # dictation's 10-second preview: not history, not memory
            return record_translation(
                source_text=req.source_text,
                translated_text=translated_text,
                translator_notes=translator_notes,
                source_lang=source_lang,
                target_lang=req.target_lang,
                context=req.context,
                channel="text",
                confidence=confidence,
                audio_filename=f"{req.audio_id}.wav" if req.audio_id else None,
                device_id=req.device_id,
                formality=formality,
                **flags,
            )

        # 1. Glossary: the whole input is a single term.
        forced = glossary_exact_match(req.source_text, source_lang, req.target_lang, req.context)
        if forced is not None:
            # Not stored as "verified": the glossary itself is the source of
            # truth, so this record stays out of memory and can't go stale
            # if the rule is later edited.
            record = save(forced, from_glossary=True)
            return respond(forced, record=record, from_glossary=True)

        # 2. Translation memory. When a glossary rule applies to part of the
        # text, only a VERIFIED memory entry is trusted -- an unverified one
        # may predate the rule, while a verified one was approved by the user.
        # Skipped when a register is forced: memory doesn't record which
        # register a past translation used.
        memory = get_memory()
        verified_only = bool(glossary_matches)
        hit = None
        if not formality:
            hit = memory.lookup(req.source_text, source_lang, req.target_lang, req.context, verified_only=verified_only)
            # Sentence-level fallback: every sentence seen before, even if
            # this exact combination of them hasn't been.
            if hit is None and not verified_only:
                hit = memory.lookup_all_sentences(req.source_text, source_lang, req.target_lang, req.context)

        if hit is not None:
            # The history copy starts unverified: verification lives on the
            # source entry, so un-verifying or correcting that one isn't
            # undermined by verified copies of it lingering in memory.
            record = save(hit.translated_text, hit.translator_notes, from_memory=True)
            return respond(hit.translated_text, hit.translator_notes, record=record,
                           from_memory=True, from_verified_memory=hit.verified)

        # 3. AI.
        examples_used = 0
        if fast:
            translated_text = translate_speech(req.source_text, source_lang, req.target_lang, req.context, formality)
            translator_notes = ""
        else:
            # Similar past translations (opted-in settings only) as reference.
            examples = example_index.find_examples(req.source_text, source_lang, req.target_lang, req.context)
            examples_used = len(examples)
            translated_text = translate_adaptive(req.source_text, source_lang, req.target_lang, context=req.context,
                                                 examples=examples, formality=formality)
            translated_text, translator_notes = parse_translation_response(translated_text)

        # Paragraph-level consistency pass: any paragraph with an established
        # translation in memory is swapped back to that phrasing. Only when
        # source and output paragraph counts line up exactly. Not with a
        # forced register: memory's phrasing may be in the other one.
        if not formality:
            translated_text, _ = apply_paragraph_consistency(
                req.source_text, translated_text, source_lang, req.target_lang, req.context
            )

        record = save(translated_text, translator_notes, glossary_applied=bool(glossary_matches))
        # A glossary-shaped result isn't fed into memory until verified: if
        # the rule is later edited or deleted, it would otherwise keep
        # surfacing as if it were still authoritative.
        if record and not glossary_matches and not formality:
            memory.add(record)
    except Exception as e:
        raise friendly_http_error(e) from e

    return respond(translated_text, translator_notes, record=record, examples_used=examples_used)


@app.post("/translate/image", response_model=ImageTranslateResponse)
def translate_image(req: ImageTranslateRequest) -> ImageTranslateResponse:
    try:
        raw_bytes = base64.b64decode(req.image_base64)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid base64 image data")

    try:
        # OCR hint for Cohere's vision call is best-effort -- None just
        # means the vision call proceeds without the accuracy assist.
        # Tries Google Vision FIRST: it's a verified, working integration,
        # unlike PaddleOCR, which was never confirmed to actually run on
        # real hardware. PaddleOCR stays as a fallback for when Google
        # Vision isn't configured (no API key set), not the other way
        # around, since a confirmed-working option should be preferred
        # over an unconfirmed one whenever both are available.
        local_ocr_text = None
        try:
            local_ocr_text = extract_full_text(raw_bytes)
        except Exception:
            pass  # Google Vision failing is not fatal -- try the fallback next

        if local_ocr_text is None:
            with tempfile.NamedTemporaryFile(suffix=".jpg", delete=True) as tmp:
                tmp.write(raw_bytes)
                tmp.flush()
                try:
                    local_ocr_text = extract_text_local(tmp.name)
                except Exception:
                    pass  # PaddleOCR failing is not fatal either -- proceed with no hint at all

        # Sent directly as a data URI -- never touches any external image
        # host, and the photo isn't kept after this request.
        data_uri = f"data:image/jpeg;base64,{req.image_base64}"

        result = analyze_image(
            data_uri,
            image_context=req.image_context,
            image_location=req.image_location,
            image_purpose=req.image_purpose,
            local_ocr_text=local_ocr_text,
        )

        source_lang = "unknown"
        # The user no longer has to type the country: the vision model
        # judges it from the photo (GPS, when allowed, narrows the place
        # search further).
        country = req.country.strip() or result.get("country", "")
        dishes_out: list[DishResult] = []
        place_out: Optional[PlaceResult] = None
        show_tooltip = False
        translated_text = ""
        summary_source = ""
        summary_translated = ""

        if result["category"] == "menu" and result["dishes"]:
            # Detect across EVERY dish name, not just the first: a menu's
            # first item is often pure kanji ("味噌汁"), which can't be told
            # apart from Chinese on its own, while kana elsewhere on the
            # same menu settles it as Japanese.
            source_lang, _ = detect_language(
                "\n".join(d.get("original_name", "") for d in result["dishes"])
            )

            # First pass: figure out what's already cached and what
            # genuinely needs translating -- deliberately BEFORE calling
            # Cohere at all, so the translation step can be ONE batched
            # call for everything new rather than one call per dish. A
            # 12-new-dish menu used to cost up to 12 separate calls here;
            # now it costs exactly 1, regardless of menu size.
            valid_dishes = [d for d in result["dishes"] if d.get("original_name", "").strip()]
            # Glossary first: a dish name that IS a glossary term takes its
            # forced translation, ahead of both the dish cache and the AI.
            glossary_dishes = {
                d["original_name"].strip(): forced
                for d in valid_dishes
                if (forced := glossary_exact_match(d["original_name"].strip(), source_lang, req.target_lang, req.context))
            }
            cached_lookups = {
                d["original_name"].strip(): get_cached_dish(d["original_name"].strip(), source_lang, req.target_lang)
                for d in valid_dishes
            }
            names_needing_translation = [
                name for name, cached in cached_lookups.items()
                if cached is None and name not in glossary_dishes
            ]

            # Set contents and size labels share the dish names' batch call.
            # Kept apart from names_needing_translation so they get no photo
            # lookup and never enter the dish archive as dishes.
            extra_translations: dict[str, str] = {}
            extras_needing_translation: list[str] = []
            for text in dict.fromkeys(
                [item["name"] for d in valid_dishes for item in d.get("set_items", [])]
                + [option["label"] for d in valid_dishes for option in d.get("price_options", [])]
            ):
                if not text or (text.isascii() and len(text) <= 3):
                    continue  # "S", "L", "500": nothing to translate
                forced = glossary_exact_match(text, source_lang, req.target_lang, req.context)
                cached = None if forced else get_cached_dish(text, source_lang, req.target_lang)
                if forced or cached:
                    extra_translations[text] = forced or cached["translated_name"]
                elif text not in names_needing_translation:
                    extras_needing_translation.append(text)

            batch_translations: dict[str, str] = {}
            batch_translation_failed = False
            if names_needing_translation or extras_needing_translation:
                try:
                    batch_translations = translate_dishes_batch(
                        names_needing_translation + extras_needing_translation,
                        source_lang, req.target_lang, req.context,
                    )
                except Exception:
                    # The batch call itself failed outright (e.g. even
                    # chat_with_retry's retries were exhausted) -- fall
                    # back to showing original text for every dish that
                    # needed translation, rather than losing the whole
                    # scan. Each still gets its own translation_failed
                    # flag below so the frontend can show the warning cue.
                    batch_translation_failed = True

            def translate_extra(text: str) -> str:
                return extra_translations.get(text) or batch_translations.get(text) or text

            # Photo lookups are independent network calls (up to 5s each);
            # run them in parallel instead of one after another, which
            # made a large menu wait on every lookup in turn.
            new_photos: dict[str, Optional[str]] = {}
            if names_needing_translation and not batch_translation_failed:
                from concurrent.futures import ThreadPoolExecutor

                with ThreadPoolExecutor(max_workers=8) as pool:
                    new_photos = dict(zip(
                        names_needing_translation,
                        pool.map(enrichment.find_dish_photo, names_needing_translation),
                    ))

            for dish in valid_dishes:
                original_name = dish["original_name"].strip()
                course = normalize_course(dish.get("section", ""), dish_text=f"{original_name} {dish.get('description', '')}")
                dietary_tags = extract_dietary_tags(original_name, dish.get("description", ""))
                food_type = classify_food_type(original_name, dish.get("description", ""))
                set_items = dish.get("set_items", [])
                # Set contents count as diet clues for this menu only, so
                # these tags are shown but not cached with the dish.
                shown_tags = extract_dietary_tags(
                    original_name, dish.get("description", ""), *(item["name"] for item in set_items)
                )

                cached = cached_lookups[original_name]
                if original_name in glossary_dishes:
                    translated_name = glossary_dishes[original_name]
                    photo_url = (cached or {}).get("photo_url")
                    translation_failed = False
                elif cached is not None:
                    translated_name = cached["translated_name"]
                    photo_url = cached.get("photo_url")
                    translation_failed = False
                elif batch_translation_failed:
                    translated_name = original_name
                    translation_failed = True
                    photo_url = None
                else:
                    translated_name = batch_translations.get(original_name, original_name)
                    translation_failed = original_name not in batch_translations
                    photo_url = new_photos.get(original_name)
                    if not translation_failed:
                        cache_dish(
                            original_name, source_lang, req.target_lang, translated_name, photo_url, result["category"],
                            course=course, dietary_tags=dietary_tags, food_type=food_type,
                            menu_source=result["visible_name"] or None,
                        )

                converted_price = None
                price_str = str(dish.get("price", "") or "").strip()
                currency_str = str(dish.get("currency", "") or "").strip()
                # The menu prints "¥" / "원" / "1,200"; conversion needs an
                # ISO code and a number. Anything that can't be resolved
                # confidently is left unconverted, never guessed.
                amount = enrichment.parse_price(price_str) if price_str else None
                iso = enrichment.normalize_currency(currency_str or price_str, source_lang) if price_str else None
                if req.home_currency and amount is not None and iso:
                    converted_price = enrichment.convert_currency(amount, iso, req.home_currency)

                dishes_out.append(DishResult(
                    original_name=original_name,
                    translated_name=translated_name,
                    price=price_str,
                    currency=currency_str,
                    converted_price=converted_price,
                    amount=amount,
                    currency_code=iso,
                    description=dish.get("description", ""),
                    section=dish.get("section", ""),
                    course=course,
                    food_type=food_type,
                    dietary_tag=shown_tags[0] if shown_tags else "",
                    photo_url=photo_url,
                    translation_failed=translation_failed,
                    is_set=dish.get("is_set"),
                    set_words=dish.get("set_words", []),
                    set_items=[
                        SetItem(original_name=item["name"], translated_name=translate_extra(item["name"]), quantity=item["quantity"])
                        for item in set_items
                    ],
                    price_options=[
                        PriceOption(
                            label=option["label"], translated_label=translate_extra(option["label"]),
                            price=option["price"], amount=enrichment.parse_price(option["price"]),
                        )
                        for option in dish.get("price_options", [])
                    ],
                ))

            summary_source = "; ".join(d.original_name for d in dishes_out)
            summary_translated = "; ".join(d.translated_name for d in dishes_out)

        elif result["category"] in ("restaurant", "landmark") and result["visible_name"]:
            source_lang, _ = detect_language(result["visible_name"])
            translated_text = translate_speech(result["visible_name"], source_lang, req.target_lang, req.context)

            # Attempt the lookup whenever a name was actually read; the
            # 90%-confidence threshold decides whether to TRUST/SHOW the
            # result versus fall back to the tooltip, not whether to try
            # at all -- see the docstring note in the response model.
            cached_place = get_cached_place(result["visible_name"], country)
            match = cached_place or enrichment.find_place(
                result["visible_name"], country, req.latitude, req.longitude
            )
            if match and not cached_place:
                cache_place(result["visible_name"], country, **{
                    k: v for k, v in match.items() if k in ("matched_name", "matched_address", "place_id", "place_type")
                })

            if match is not None and result["confidence"] >= 0.90:
                place_out = PlaceResult(found=True, matched_name=match["matched_name"], matched_address=match["matched_address"])
            else:
                show_tooltip = True

            summary_source = result["visible_name"]
            summary_translated = translated_text

        else:
            extracted = result["extracted_text"]
            if extracted:
                source_lang, _ = detect_language(extracted)
                translated_text = translate_adaptive(extracted, source_lang, req.target_lang, context=req.context)
                translated_text, _ = parse_translation_response(translated_text)
            summary_source = extracted
            summary_translated = translated_text

        if summary_source:
            record_translation(
                source_text=summary_source,
                translated_text=summary_translated,
                source_lang=source_lang,
                target_lang=req.target_lang,
                context=req.context,
                channel="image",
                confidence=result["confidence"],
                device_id=req.device_id,
            )

    except HTTPException:
        raise
    except Exception as e:
        raise friendly_http_error(e) from e

    return ImageTranslateResponse(
        category=result["category"],
        confidence=result["confidence"],
        detected_lang=source_lang,
        dishes=dishes_out,
        place=place_out,
        show_not_found_tooltip=show_tooltip,
        extracted_text=result["extracted_text"],
        translated_text=translated_text,
        country=country,
    )


class BrowsedDish(BaseModel):
    original_name: str
    translated_name: str
    source_lang: str
    photo_url: Optional[str] = None
    course: str
    food_type: str = "unknown"
    dietary_tags: list[str] = []
    menu_source: Optional[str] = None


class MenuBrowseResponse(BaseModel):
    dishes: list[BrowsedDish]
    courses: list[str]
    # Every source language actually present in the cache (regardless of
    # the source_lang filter applied to `dishes` above) -- lets the
    # frontend's "Change" origin-language picker only offer languages
    # that actually have scanned dishes, not the full static language list.
    available_source_langs: list[str]


@app.get("/dishes", response_model=MenuBrowseResponse)
def browse_dishes(target_lang: str = "English", source_lang: str = "") -> MenuBrowseResponse:
    """Every dish scanned so far (across all menus, all devices -- this
    cache is deliberately shared, same as translation memory), for the
    menu-browser page. Grouping by course happens on the frontend; this
    just returns the flat list plus the fixed course ordering so the
    pill bar can be built consistently. source_lang narrows to one
    origin language at a time -- mixing, say, Korean and Japanese dishes
    into one undifferentiated list wouldn't match a single "currently
    translating from" country card the way the page is designed around.
    """
    unfiltered = list_all_dishes(target_lang=target_lang)
    available_source_langs = sorted({d.get("source_lang", "") for d in unfiltered if d.get("source_lang")})

    raw = unfiltered
    if source_lang:
        raw = [d for d in raw if d.get("source_lang") == source_lang]
    dishes = [
        BrowsedDish(
            original_name=d.get("original_name", ""),
            translated_name=d.get("translated_name", ""),
            source_lang=d.get("source_lang", ""),
            photo_url=d.get("photo_url"),
            course=d.get("course", "Others"),
            food_type=d.get("food_type", "unknown"),
            dietary_tags=d.get("dietary_tags", []),
            menu_source=d.get("menu_source"),
        )
        for d in raw
    ]
    return MenuBrowseResponse(dishes=dishes, courses=list(COURSES), available_source_langs=available_source_langs)


class ClearDishHistoryResponse(BaseModel):
    cleared_count: int


@app.delete("/dishes", response_model=ClearDishHistoryResponse)
def clear_dish_history() -> ClearDishHistoryResponse:
    """Wipes the permanent dish archive entirely -- a genuine "start over"
    action, distinct from the frontend's in-session startNewSession()
    (which only clears what one device is currently showing without
    touching the shared backend archive at all).
    """
    count = clear_dish_cache()
    return ClearDishHistoryResponse(cleared_count=count)


class CurrencyRateResponse(BaseModel):
    from_currency: str
    to_currency: str
    rate: Optional[float] = None


@app.get("/currency-rate", response_model=CurrencyRateResponse)
def currency_rate(from_currency: str, to_currency: str) -> CurrencyRateResponse:
    """Exchange rate for converting menu prices on the phone, so changing
    the home currency updates every price without rescanning. Cached for
    an hour server-side (enrichment._get_rate); rate is null when the
    lookup fails or either code is unknown."""
    src, dst = from_currency.strip().upper(), to_currency.strip().upper()
    valid = lambda c: len(c) == 3 and c.isascii() and c.isalpha()  # noqa: E731
    rate = None
    if valid(src) and valid(dst):
        rate = 1.0 if src == dst else enrichment._get_rate(src, dst)
    return CurrencyRateResponse(from_currency=src, to_currency=dst, rate=rate)


class DetectRegionsRequest(BaseModel):
    image_base64: str  # raw base64, same convention as ImageTranslateRequest


class TextRegion(BaseModel):
    text: str
    vertices: list[dict]


class DetectRegionsResponse(BaseModel):
    regions: list[TextRegion]
    available: bool  # False when GOOGLE_VISION_API_KEY isn't configured --
                      # lets the frontend hide the region-picker UI entirely
                      # rather than show it and have every request fail


@app.post("/detect-regions", response_model=DetectRegionsResponse)
def detect_regions(req: DetectRegionsRequest) -> DetectRegionsResponse:
    """Foundation for a 'wall of text' style feature: finds distinct
    blocks of text in an image with their bounding boxes, WITHOUT
    translating anything yet -- a fast, free detection-only pass someone
    can build a tappable region-picker UI on top of. Deliberately
    separate from /translate/image: this never calls Cohere, and doesn't
    touch the dish cache, translation memory, or history log.
    """
    try:
        raw_bytes = base64.b64decode(req.image_base64)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid base64 image data")

    regions = detect_text_regions(raw_bytes)

    if regions is None:
        # Distinguishes "not configured / call failed" from "configured,
        # ran successfully, found nothing" -- the caller shouldn't treat
        # these the same way (one means "don't offer this feature at
        # all", the other means "this specific image had no text").
        return DetectRegionsResponse(regions=[], available=False)

    return DetectRegionsResponse(
        regions=[TextRegion(text=r["text"], vertices=r["vertices"]) for r in regions],
        available=True,
    )


class TranslateRegionsRequest(BaseModel):
    texts: list[str]
    target_lang: str = "English"
    context: SettingName = "General"
    # Set from the "What are you scanning?" hint at scan time -- this is
    # the ONLY category-like signal available here, since /detect-regions
    # deliberately never runs Cohere classification at all (that's the
    # whole point of it being fast and free). When true: dietary tags
    # already cover the useful context for a menu, so translator's notes
    # are suppressed as redundant, and each result gets grouped into a
    # menu section the same way a full menu scan does, instead of being
    # shown as one flat list of unrelated text blocks.
    is_menu: bool = False
    device_id: Optional[str] = None


class TranslatedRegion(BaseModel):
    text: str
    translated_text: str
    translator_notes: str = ""
    course: str = ""
    food_type: str = ""
    source_lang: str = ""  # detected language of this region's text


class TranslateRegionsResponse(BaseModel):
    results: list[TranslatedRegion]


@app.post("/translate/regions", response_model=TranslateRegionsResponse)
def translate_regions(req: TranslateRegionsRequest) -> TranslateRegionsResponse:
    """Translates a user-selected SET of wall-of-text regions together,
    rather than one at a time -- lets someone tap several blocks of
    interest and translate them as one batch. Each region's text was
    already read by detect_text_regions() (Google Vision), so this only
    ever does a plain text translation, never re-touching the image or
    calling Cohere's vision model again.

    Menu framing is deliberately handled differently from everything
    else here: notes are suppressed (dietary tags already carry the
    useful context a menu needs) and each result gets a course/food_type
    classification so the results can be grouped into sections instead
    of shown as an undifferentiated list -- consistent with how a full
    menu scan already works, just applied to a hand-picked set of blocks
    instead of the whole image.
    """
    try:
        texts = [t for t in req.texts if t.strip()]

        # Regions come from one photo, so they share a language; grouping
        # by detected language keeps each batch call single-language
        # while still costing one call per group (per 25 regions), not one
        # per region. Detection itself is local and free.
        by_lang: dict[str, list[int]] = {}
        for i, text in enumerate(texts):
            lang, _ = detect_language(text)
            by_lang.setdefault(lang, []).append(i)

        translations: dict[int, tuple[str, str]] = {}
        lang_of = {i: lang for lang, indices in by_lang.items() for i in indices}
        for lang, indices in by_lang.items():
            group = [texts[i] for i in indices]
            if req.is_menu:
                mapping = translate_dishes_batch(group, lang, req.target_lang, req.context)
                for i, text in zip(indices, group):
                    translations[i] = (mapping.get(text, text), "")
            else:
                for i, pair in zip(indices, translate_segments_batch(group, lang, req.target_lang, req.context)):
                    translations[i] = pair

        results = []
        for i, text in enumerate(texts):
            translated, notes = translations[i]
            if req.is_menu:
                results.append(TranslatedRegion(
                    text=text, translated_text=translated, translator_notes="",
                    course=normalize_course("", dish_text=text), food_type=classify_food_type(text),
                    source_lang=lang_of[i],
                ))
            else:
                results.append(TranslatedRegion(
                    text=text, translated_text=translated, translator_notes=notes,
                    course="", food_type="", source_lang=lang_of[i],
                ))
    except Exception as e:
        raise friendly_http_error(e) from e

    return TranslateRegionsResponse(results=results)


@app.get("/translate/setting")
def resolve_setting(name: str = ""):
    """Which setting a typed name stands for (its local names, from
    SETTING_NAMES in .env). known: the name is one of them."""
    typed = name.strip()
    return {"setting": canonical_setting(typed), "known": is_setting_name(typed)}


class CheckRequest(BaseModel):
    text: str
    # The language the sentence is written in -- normally the one being
    # spoken on the trip. "auto" detects it.
    lang: str = "auto"
    explain_lang: str = "en"  # language of the explanations
    context: SettingName = "General"
    formality: Optional[str] = None  # "formal" / "casual" to aim for that register


class CheckChange(BaseModel):
    from_text: str
    to_text: str
    why: str


class CheckAlternative(BaseModel):
    text: str
    note: str


class CheckResponse(BaseModel):
    lang: str
    verdict: str  # natural | understandable | wrong
    corrected: str
    meaning: str
    register: str
    changes: list[CheckChange]
    alternatives: list[CheckAlternative]


@app.post("/translate/check", response_model=CheckResponse)
def check_my_sentence(req: CheckRequest) -> CheckResponse:
    """Check my sentence: the learner wrote it in the local language; send
    back the natural version, what theirs actually says, and why. Not
    logged to history or translation memory -- it isn't a translation."""
    lang = req.lang
    if not lang or lang == "auto":
        lang, _ = detect_language(req.text)
    try:
        result = sentence_check.check_sentence(
            req.text, lang, req.explain_lang or "en", req.context,
            req.formality if req.formality in ("formal", "casual") else None,
        )
    except sentence_check.CheckError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise friendly_http_error(e, "sentence checker") from e
    return CheckResponse(
        lang=lang,
        verdict=result["verdict"],
        corrected=result["corrected"],
        meaning=result["meaning"],
        register=result["register"],
        changes=[CheckChange(from_text=c["from"], to_text=c["to"], why=c["why"]) for c in result["changes"]],
        alternatives=[CheckAlternative(**a) for a in result["alternatives"]],
    )


class WordLookupRequest(BaseModel):
    word: str
    sentence: str = ""  # the text it was tapped in -- decides which meaning
    lang: str = "auto"  # language of the word; "auto" detects from the sentence
    explain_lang: str = "en"


class WordLookupResponse(BaseModel):
    word: str
    lang: str
    lemma: str
    pos: str = ""
    meaning: str
    note: str = ""
    other_meanings: list[str] = []
    basic: bool = False  # True: plain translation only (the AI answer was unusable)


@app.post("/translate/word", response_model=WordLookupResponse)
def lookup_word(req: WordLookupRequest) -> WordLookupResponse:
    """Tap a word: dictionary form + meaning in this sentence. Not logged."""
    lang = req.lang
    if not lang or lang == "auto":
        lang, _ = detect_language(req.sentence or req.word)
    explain = req.explain_lang or "en"
    try:
        r = word_lookup.lookup_word(req.word, lang, explain, req.sentence)
        return WordLookupResponse(word=req.word.strip(), lang=lang, **r)
    except cohere.errors.TooManyRequestsError as e:
        raise friendly_http_error(e, "word lookup") from e
    except word_lookup.LookupError_ as e:
        if not req.word.strip() or len(req.word.strip()) > word_lookup.MAX_WORD_CHARS:
            raise HTTPException(status_code=400, detail=str(e))
    except Exception:
        pass
    # Fallback: at least the plain meaning of the word.
    try:
        meaning = translate_speech(req.word.strip(), lang, explain, "General")
    except Exception as e:
        raise friendly_http_error(e, "word lookup") from e
    return WordLookupResponse(word=req.word.strip(), lang=lang, lemma=req.word.strip(), meaning=meaning, basic=True)


class DocumentTranslateRequest(BaseModel):
    filename: str
    file_base64: str
    source_lang: Optional[str] = "auto"
    target_lang: str = "en"
    formality: str = "auto"


class DocumentTranslateResponse(BaseModel):
    filename: str
    file_base64: str


MAX_DOCUMENT_BYTES = 20 * 1024 * 1024


@app.post("/translate/document", response_model=DocumentTranslateResponse)
def translate_document(req: DocumentTranslateRequest) -> DocumentTranslateResponse:
    """Whole-file translation via DeepL, keeping the layout (Word,
    PowerPoint, Excel, PDF, text, HTML). Glossary rules don't apply here:
    DeepL translates the file on its side."""
    try:
        content = base64.b64decode(req.file_base64)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid file data")
    if len(content) > MAX_DOCUMENT_BYTES:
        raise HTTPException(status_code=413, detail="Files up to 20 MB are supported.")
    try:
        translated = deeplClient.translate_document(
            req.filename, content, req.source_lang or "auto", req.target_lang,
            req.formality if req.formality in ("formal", "casual") else None,
        )
    except deeplClient.DocumentError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise friendly_http_error(e, "document translator") from e
    stem, ext = os.path.splitext(req.filename)
    return DocumentTranslateResponse(
        filename=f"{stem} ({req.target_lang}){ext}",
        file_base64=base64.b64encode(translated).decode("ascii"),
    )


@app.get("/translate/health")
def health() -> dict:
    return {"status": "ok"}

# Serve the built Vue frontend once `npm run build` has produced frontend/dist.
# This lets one container serve both the API and the UI in production.
frontend_dist = os.path.join(os.path.dirname(__file__), "..", "frontend", "dist")
if os.path.isdir(frontend_dist):
    print(f"Serving frontend from {frontend_dist}")
    app.mount("/", StaticFiles(directory=frontend_dist, html=True), name="static")