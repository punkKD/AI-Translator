"""Real-time interpretation over a WebSocket.

Mounted at /translate/realtime to match the existing /translate/* routes.
Serves TWO client modes over the same socket:

  * mode="interpret" (default) -- RealtimeView. Server transcribes AND
    translates, streaming both back. Full session recorded: WAV audio +
    a turn-by-turn JSON record (functions/sessions.py) -- this is the
    realtime History page.
  * mode="dictation"           -- TextTranslateView's mic. Server only
    transcribes; the client does its own translation via /translate/text.
    Audio IS still recorded (just the WAV, no turns/session JSON -- there's
    no "conversation" to store, just one clip), and its id is handed back
    to the client so it can be attached to whichever /translate/text call
    the dictation ultimately produces. That's what lets the Text History
    page show a mic recording alongside a typed/dictated translation.

Utterance handling
------------------
Speech is chunked by silence (AudioBuffer). While a single utterance is
still ongoing, every 10 seconds the whole thing spoken so far is
re-transcribed and re-translated, and the result REPLACES the previous one
for that same turn id, rather than starting a new turn. A real pause still
closes the turn for good.

Protocol
--------
Client -> server:
  * binary frames: raw Int16 little-endian mono PCM at 16kHz
  * {"type": "config", "source_lang": "auto", "target_lang": "en",
     "context": "General", "mode": "interpret" | "dictation",
     "device_id": "..."}
  * {"type": "stop"}   -- flush whatever is still buffered, finalize recording

Server -> client:
  * {"type": "ready", "sample_rate": 16000}
  * {"type": "speech_start"} / {"type": "speech_end"}
  * {"type": "transcript", "id": n, "text": ..., "detected_lang": ...,
     "confidence": ..., "lang_candidates": [{"lang":..., "confidence":...}, ...],
     "final": bool}
  * {"type": "translation", "id": n, "text": ..., "final": bool}
      -- only sent in "interpret" mode
  * {"type": "session_saved", "id": "<session_id>"}
      -- sent once, after "stop", only in "interpret" mode with content
  * {"type": "audio_saved", "audio_id": "<uuid>"}
      -- sent once, after "stop", only in "dictation" mode with content.
      audio_id has no extension; the file itself is "<audio_id>.wav".
  * {"type": "error", "message": ...}
  * {"type": "stopped"}
      -- the last message after "stop": every transcript and translation
      has been sent and the session saved. Safe to close the socket.
"""

import asyncio
import json
import logging
import time
from dataclasses import dataclass

import numpy as np
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from functions.audioBuffer import SAMPLE_RATE, AudioBuffer
from functions.audioStore import SessionAudioWriter
from functions.sessions import Session, new_session_id
from functions.speechToText import transcribe_pcm
from functions.textTranslator import translate_speech
from functions.storage import record_translation
from functions.translationMemory import get_memory
from functions.glossary import find_matches, exact_match as glossary_exact_match
from functions.settingNames import canonical_setting
from functions.friendlyErrors import friendly_message

logger = logging.getLogger(__name__)

router = APIRouter()

# Recordings shorter than this are almost certainly an accidental tap
# (mic opened and closed with nothing said) -- not worth keeping.
MIN_KEEPABLE_AUDIO_S = 0.4

# After "stop", how long to wait for the last transcripts and translations
# before saving and saying "stopped" anyway.
STOP_WAIT_S = 30.0


@dataclass
class SessionConfig:
    source_lang: str = "auto"
    target_lang: str = "en"
    context: str = "General"
    mode: str = "interpret"  # "interpret" | "dictation"
    # Keep the audio? Off: nothing is written to disk -- an interpret
    # session still keeps its transcript in History, dictation keeps none.
    # Clients ask for it explicitly; the default stays on for older ones.
    record: bool = True
    device_id: str | None = None
    counter: int = 0

    def whisper_language(self):
        """Whisper expects None for auto-detect, not the string 'auto'."""
        return None if self.source_lang == "auto" else self.source_lang


def pcm16_to_float32(data: bytes) -> np.ndarray:
    """Convert Int16 LE bytes into the float32 [-1, 1] range Whisper expects."""
    ints = np.frombuffer(data, dtype="<i2")
    return (ints.astype(np.float32) / 32768.0).copy()


@router.websocket("/translate/realtime")
async def realtime_ws(ws: WebSocket) -> None:
    await ws.accept()

    config = SessionConfig()
    buffer = AudioBuffer()
    transcribe_lock = asyncio.Lock()
    pending: set = set()
    # Turn ids whose final result has already been sent. An interim
    # (10s-mark) task for the same turn can finish AFTER the final one --
    # its translation call is slower, say -- and must not overwrite it.
    finalized_turns: set[int] = set()

    active_turn_id: int | None = None
    # Offset (seconds into the recording) at which the CURRENT utterance's
    # speech began -- captured once at speech_start, used to timestamp the
    # turn once it's transcribed. Only meaningful in "interpret" mode.
    active_turn_offset = 0.0

    # Audio is recorded in BOTH modes now. "session" (turns + JSON record)
    # is interpret-only -- dictation has no conversation to structure, just
    # one WAV clip identified by dictation_audio_id.
    audio_writer: SessionAudioWriter | None = None
    session: Session | None = None
    dictation_audio_id: str | None = None
    recording_finalized = False  # guards against double-closing the WAV file
    started = False
    started_at = 0.0

    def ensure_recording_started() -> None:
        nonlocal audio_writer, session, dictation_audio_id, started, started_at
        if started:
            return
        started, started_at = True, time.monotonic()
        if config.mode == "interpret":
            session = Session(config.source_lang, config.target_lang, config.context, device_id=config.device_id)
            if config.record:
                audio_writer = SessionAudioWriter(session.id)
        elif config.mode == "dictation" and config.record:
            dictation_audio_id = new_session_id()
            audio_writer = SessionAudioWriter(dictation_audio_id)

    def elapsed() -> float:
        if audio_writer is not None:
            return audio_writer.current_offset_seconds()
        return time.monotonic() - started_at if started else 0.0

    await ws.send_json({"type": "ready", "sample_rate": SAMPLE_RATE})

    async def handle_utterance(
        audio: np.ndarray, turn_id: int, is_final: bool, offset_seconds: float
    ) -> None:
        """Transcribe, then (in interpret mode) translate.

        is_final=False means the utterance is still ongoing -- this is a
        10-second interim update, not the finished result.
        """
        try:
            async with transcribe_lock:
                text, detected, confidence, lang_candidates = await asyncio.to_thread(
                    transcribe_pcm, audio, config.whisper_language()
                )

            if not text or (not is_final and turn_id in finalized_turns):
                return

            await ws.send_json(
                {
                    "type": "transcript",
                    "id": turn_id,
                    "text": text,
                    "detected_lang": detected,
                    "confidence": confidence,
                    "lang_candidates": [{"lang": lang, "confidence": conf} for lang, conf in lang_candidates],
                    "final": is_final,
                }
            )

            if config.mode == "dictation":
                if is_final:
                    finalized_turns.add(turn_id)
                return

            from_memory = from_glossary = False
            glossary_matches = []
            forced = None if detected == config.target_lang else glossary_exact_match(
                text, detected, config.target_lang, config.context
            )
            if detected == config.target_lang:
                translated = text
            elif forced is not None:
                # The whole utterance is one glossary term -- answered
                # directly, no translation call.
                translated, from_glossary = forced, True
            else:
                # Check memory BEFORE calling Cohere -- mirrors main.py's
                # text-translate endpoint exactly, which realtimeSocket.py
                # never did before this: every utterance called the API
                # unconditionally, even for a phrase already translated a
                # hundred times before. Glossary matches bypass memory
                # entirely in both directions, same reasoning as main.py:
                # a glossary rule added or changed after a phrase was
                # cached shouldn't be silently overridden by a stale
                # memory hit, and a glossary-forced result shouldn't
                # itself get written into memory as if it were an
                # ordinary translation.
                # When a glossary rule applies, only a user-verified memory
                # entry is trusted (an unverified one may predate the rule).
                glossary_matches = find_matches(text, detected, config.target_lang, config.context)
                hit = get_memory().lookup(
                    text, detected, config.target_lang, config.context,
                    verified_only=bool(glossary_matches),
                )

                if hit is not None:
                    translated, from_memory = hit.translated_text, True
                else:
                    translated = await asyncio.to_thread(
                        translate_speech, text, detected, config.target_lang, config.context
                    )

            if not is_final and turn_id in finalized_turns:
                return  # the final result overtook this interim one
            if is_final:
                finalized_turns.add(turn_id)

            await ws.send_json(
                {"type": "translation", "id": turn_id, "text": translated, "final": is_final}
            )

            # Every finalized turn (interim or not) updates the session
            # record in memory -- interim updates replace the same turn id,
            # matching how the frontend's own turn list already behaves.
            if session is not None:
                session.add_or_replace_turn(
                    turn_id, offset_seconds, text, translated, detected
                )

            # Only the settled result gets logged to the translation corpus
            # -- interim (10s-mark) updates get overwritten by the next one
            # anyway, so recording them would just fill it with fragments.
            if is_final:
                record = record_translation(
                    source_text=text,
                    translated_text=translated,
                    source_lang=detected,
                    target_lang=config.target_lang,
                    context=config.context,
                    channel="realtime",
                    confidence=confidence,
                    device_id=config.device_id,
                    from_memory=from_memory,
                    from_glossary=from_glossary,
                    glossary_applied=bool(glossary_matches),
                )
                get_memory().add(record)  # the index itself skips memory repeats and glossary results

        except WebSocketDisconnect:
            pass
        except Exception as exc:  # noqa: BLE001
            _, message = friendly_message(exc)  # logs the full error
            try:
                await ws.send_json({"type": "error", "message": message})
            except Exception:
                pass

    def spawn(coro) -> None:
        task = asyncio.create_task(coro)
        pending.add(task)
        task.add_done_callback(pending.discard)

    async def finalize_recording() -> None:
        """Called on 'stop' or disconnect. Finalizes whatever was being
        recorded (an interpret session, or a dictation audio clip), and
        tells the client what it needs to know about the result. Safe to
        call at most once -- guarded by recording_finalized so a clean
        'stop' followed by the connection closing anyway doesn't try to
        close the same WAV file twice.
        """
        nonlocal recording_finalized
        if not started or recording_finalized:
            return
        recording_finalized = True

        if audio_writer is not None:
            path, duration = audio_writer.finalize()
        else:
            path, duration = None, elapsed()  # not recording: transcript only

        if config.mode == "interpret":
            if session is None or not session.turns:
                # Nothing was ever transcribed -- no point keeping an
                # empty recording.
                if path:
                    path.unlink(missing_ok=True)
                return
            record = session.finalize(duration, audio_filename=path.name if path else None)
            if record:
                try:
                    await ws.send_json({"type": "session_saved", "id": record["id"]})
                except Exception:
                    pass  # socket may already be closing

        elif config.mode == "dictation" and path is not None:
            if duration < MIN_KEEPABLE_AUDIO_S:
                path.unlink(missing_ok=True)
                return
            try:
                await ws.send_json({"type": "audio_saved", "audio_id": dictation_audio_id})
            except Exception:
                pass

    try:
        while True:
            message = await ws.receive()

            if message["type"] == "websocket.disconnect":
                break

            # --- Control messages ---
            text_payload = message.get("text")
            if text_payload is not None:
                try:
                    payload = json.loads(text_payload)
                except json.JSONDecodeError:
                    continue

                kind = payload.get("type")

                if kind == "config":
                    config.source_lang = payload.get("source_lang", config.source_lang)
                    config.target_lang = payload.get("target_lang", config.target_lang)
                    config.context = canonical_setting(payload.get("context", config.context)) or "General"
                    config.mode = payload.get("mode", config.mode)
                    config.device_id = payload.get("device_id", config.device_id)
                    if not started and "record" in payload:  # fixed once the session starts
                        config.record = bool(payload["record"])
                    ensure_recording_started()

                elif kind == "stop":
                    audio = buffer.force_flush()
                    if audio is not None and active_turn_id is not None:
                        spawn(handle_utterance(audio, active_turn_id, is_final=True, offset_seconds=active_turn_offset))
                    active_turn_id = None
                    # Finish what's still being transcribed and translated
                    # first -- usually the last thing said, right before
                    # the tap -- so it's sent and saved, not cut off.
                    if pending:
                        await asyncio.wait(list(pending), timeout=STOP_WAIT_S)
                    await finalize_recording()
                    try:
                        await ws.send_json({"type": "stopped"})
                    except Exception:
                        pass  # the client already went
                continue

            # --- Audio frames ---
            raw = message.get("bytes")
            if raw is None:
                continue

            if audio_writer is not None:
                audio_writer.write_frame(raw)

            frame = pcm16_to_float32(raw)
            was_speaking = buffer.is_speaking
            buffer.add(frame)

            if buffer.is_speaking and not was_speaking:
                config.counter += 1
                active_turn_id = config.counter
                active_turn_offset = elapsed()
                await ws.send_json({"type": "speech_start", "id": active_turn_id})

            if buffer.should_interim_flush():
                audio = buffer.peek()
                if audio is not None and active_turn_id is not None:
                    spawn(handle_utterance(audio, active_turn_id, is_final=False, offset_seconds=active_turn_offset))

            if buffer.should_flush():
                audio = buffer.flush()
                await ws.send_json({"type": "speech_end", "id": active_turn_id})
                if audio is not None and active_turn_id is not None:
                    spawn(handle_utterance(audio, active_turn_id, is_final=True, offset_seconds=active_turn_offset))
                active_turn_id = None

    except WebSocketDisconnect:
        pass
    except Exception:
        logger.exception("realtime socket error")
    finally:
        for task in list(pending):
            task.cancel()
        # Covers the disconnect-without-a-clean-"stop" case (e.g. the phone's
        # network drops mid-conversation). Guarded by recording_finalized, so
        # this is a no-op if "stop" already ran finalize_recording() above.
        if started and not recording_finalized:
            has_content = (session is not None and session.turns) or (config.mode == "dictation" and audio_writer is not None)
            if has_content:
                await finalize_recording()
            elif audio_writer is not None:
                audio_writer.discard()
