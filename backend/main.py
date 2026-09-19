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
from functions.storage import record_translation
from functions.translationMemory import get_memory


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Preload Whisper so the first spoken utterance isn't slow. Set
    # WHISPER_PRELOAD=0 to skip this and load lazily instead.
    if os.getenv("WHISPER_PRELOAD", "1") == "1":
        import asyncio

        from functions.speechToText import warm_up

        await asyncio.to_thread(warm_up)
    yield


app = FastAPI(title="KD Translate APP", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# WebSocket route for real-time interpretation: /translate/realtime
app.include_router(realtime_router)
app.include_router(history_router)

class TextTranslateRequest(BaseModel):
    source_text: str
    source_lang: Optional[str] = "auto"
    target_lang: str = "English"
    # Conversation/document setting: "Office", "Restaurant", a custom
    # free-text description, or "General" to let the model decide.
    context: Optional[str] = "General"
    # Set by useDictation.js's final translate() call after the mic stops --
    # the id the /translate/realtime socket handed back once it finished
    # writing that dictation's audio to disk. Links this text translation
    # to a playable recording in the Text History page.
    audio_id: Optional[str] = None
    # Persistent per-browser identifier (useDeviceId.js), used only to scope
    # what the History pages show this device -- not used for translation,
    # memory, or alignment, which all keep operating across every device.
    device_id: Optional[str] = None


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


class ImageTranslateRequest(BaseModel):
    image_url: str
    image_context: str
    image_location: str
    image_purpose: str
    target_lang: str = "English"


class ImageTranslateResponse(BaseModel):
    identified_text: str
    detected_lang: str
    # Now a float, matching detect_language's new return type.
    confidence: Optional[float] = None
    translated_text: str


@app.post("/translate/text", response_model=TextTranslateResponse)
def translate_text(req: TextTranslateRequest)-> TextTranslateResponse:
    if not req.source_text.strip():
        raise HTTPException(status_code=400, detail="Text cannot be empty")

    try:
        candidates = detect_languages(req.source_text, top_n=3)
        source_lang, confidence = candidates[0] if candidates else ("unknown", 0.0)
        candidate_payload = [{"lang": lang, "confidence": conf} for lang, conf in candidates]

        # Translation memory: reuse a previous translation of this exact (or
        # near-identical) text for this language pair + setting, rather than
        # calling the model again. Saves cost and guarantees the same phrase
        # always comes back the same way.
        memory = get_memory()
        hit = memory.lookup(req.source_text, source_lang, req.target_lang, req.context)

        if hit is not None:
            print(f"[memory] hit (similarity={hit.similarity:.2f}) for: {req.source_text[:40]!r}")
            return TextTranslateResponse(
                detected_lang=source_lang,
                confidence=confidence,
                detected_lang_candidates=candidate_payload,
                translator_notes=hit.translator_notes,
                translated_text=hit.translated_text,
                from_memory=True,
            )

        translated_text = translate_adaptive(req.source_text, source_lang, req.target_lang, context=req.context)
        translated_text, translator_notes = parse_translation_response(translated_text)
        print(f"Detected Language: {source_lang}, Confidence: {confidence}, Translated Text: {translated_text}, Translator Notes: {translator_notes}")

        record = record_translation(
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
        )
        memory.add(record)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

    return TextTranslateResponse(
        detected_lang=source_lang,
        confidence=confidence,
        detected_lang_candidates=candidate_payload,
        translator_notes=translator_notes,
        translated_text=translated_text,
    )


@app.post("/translate/image", response_model=ImageTranslateResponse)
def translate_image(req: ImageTranslateRequest)-> ImageTranslateResponse:
    try:
        identified_text = detect_image(
            req.image_url,
            image_context=req.image_context,
            image_location=req.image_location,
            image_purpose=req.image_purpose,
        )
        source_lang, confidence = detect_language(identified_text)
        translated_text = translate_adaptive(identified_text, source_lang, req.target_lang)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

    return ImageTranslateResponse(
        identified_text=identified_text,
        detected_lang=source_lang,
        confidence=confidence,
        translated_text=translated_text,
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