"""History endpoints: list/detail/export for both text translations and
realtime sessions. Backs the two dedicated History pages in the frontend.

Text history reads from storage.py's existing append-only translation log.
A text record MAY carry an audio_filename now -- set when it came from a
dictated (mic) session in the text view, via TextTranslateRequest.audio_id
in main.py. The .wav itself lives in the same directory realtime session
audio uses (functions/audioStore.py's AUDIO_DIR); text records just
reference a filename there directly rather than going through
audio_path_for() (which expects a bare id and appends its own ".wav" --
these records already store the full filename with extension).

Realtime history reads from sessions.py's per-session JSON files.

Deletion: text history is backed by an append-only log, so removing a
record means rewriting the day-file it lives in with that record filtered
out (storage.delete_record / storage.clear_channel) -- NOT simply
truncating files, which would also destroy realtime-channel data the
translation memory and word-alignment script depend on. Realtime sessions
are one-file-per-session already, so clearing them is just deleting files.

Ownership: records belong to an account when the person is logged in
(stored as "u:<id>"), otherwise to the phone's device_id. Every endpoint
works out the owner from the login cookie or the device_id it was sent
(authRoutes.request_owner). Lists only show the owner's records, and
single-record endpoints treat a record belonging to someone else exactly
like one that doesn't exist, so nobody can probe for other people's ids.
With no owner at all, nothing is shown or deleted.
"""

from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import BaseModel

from functions.storage import iter_records, delete_record, clear_channel, get_record, update_record
from functions import retention, sessions
from functions import accounts
from functions.authRoutes import current_user, request_owner
from functions.audioStore import audio_path_for, AUDIO_DIR
from functions.translationMemory import get_memory

router = APIRouter(prefix="/translate/history")


# ----------------------------------------------------------- your data ----

@router.get("/retention")
def retention_policy():
    """How long history is kept, for the "Your data" sheet. 0 = until deleted."""
    return {"keep_days": retention.keep_days()}


@router.delete("/all")
def delete_all_my_data(request: Request, device_id: str = ""):
    """The "Delete all my data" button: everything this phone made, or
    when logged in everything the account has, saved words included.
    Someone is required -- without one this would delete everyone's."""
    owner = request_owner(request, device_id)
    if not owner:
        raise HTTPException(status_code=400, detail="device_id is required")
    removed = retention.delete_device_data(owner)
    user = current_user(request)
    if user:
        accounts.clear_user_data(user["id"])
    return removed


def _owned_or_404(record: Optional[dict], device_id: Optional[str], not_found_detail: str) -> dict:
    """Shared ownership check: 404s identically whether the record is
    missing OR belongs to a different device, so a caller can't probe
    whether an id exists by comparing error responses."""
    if record is None or device_id is None:
        raise HTTPException(status_code=404, detail=not_found_detail)
    if record.get("device_id") != device_id:
        raise HTTPException(status_code=404, detail=not_found_detail)
    return record


# ---------------------------------------------------------------- text ----

@router.get("/text")
def list_text_history(request: Request, limit: int = 50, offset: int = 0, device_id: Optional[str] = None):
    """Newest-first text translations of this phone or account."""
    device_id = request_owner(request, device_id)
    if device_id is None:
        return []
    records = [r for r in iter_records() if r.get("channel") == "text" and r.get("device_id") == device_id]
    records.sort(key=lambda r: r.get("timestamp", ""), reverse=True)
    return records[offset : offset + limit]


@router.get("/text/{record_id}")
def get_text_record(record_id: str, request: Request, device_id: Optional[str] = None):
    """Single record detail, for the Text History detail page."""
    device_id = request_owner(request, device_id)
    return _owned_or_404(get_record(record_id), device_id, "Record not found")


@router.get("/text/{record_id}/audio")
def get_text_audio(record_id: str, request: Request, device_id: Optional[str] = None):
    """Serves a dictated record's WAV, if it has one."""
    device_id = request_owner(request, device_id)
    record = _owned_or_404(get_record(record_id), device_id, "Audio not found")
    if not record.get("audio_filename"):
        raise HTTPException(status_code=404, detail="Audio not found")

    path = AUDIO_DIR / record["audio_filename"]
    if not path.exists():
        raise HTTPException(status_code=404, detail="Audio file missing on disk")

    return FileResponse(
        path,
        media_type="audio/wav",
        filename=f"translation-{record_id[:8]}.wav",
    )


@router.get("/text/{record_id}/export")
def export_text_record(record_id: str, request: Request, device_id: Optional[str] = None):
    """Plain .txt download: original text, translation, and notes."""
    device_id = request_owner(request, device_id)
    record = _owned_or_404(get_record(record_id), device_id, "Record not found")

    lines = [
        f"Translated: {record.get('timestamp', '')}",
        f"Language: {record.get('source_lang', '')} -> {record.get('target_lang', '')}",
        f"Setting: {record.get('context', 'General')}",
        "",
        "Original:",
        record.get("source_text", ""),
        "",
        "Translation:",
        record.get("translated_text", ""),
    ]
    if record.get("translator_notes"):
        lines += ["", "Translator's notes:", record["translator_notes"]]

    content = "\n".join(lines)
    filename = f"translation-{record_id[:8]}.txt"
    return PlainTextResponse(
        content,
        media_type="text/plain; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


class TextRecordUpdate(BaseModel):
    device_id: Optional[str] = None
    # True = "this translation is correct"; False = withdraw that.
    verified: Optional[bool] = None
    # A corrected translation. Saving one also marks the record verified --
    # the user just wrote it, so it's the best-known answer for this text.
    translated_text: Optional[str] = None


@router.patch("/text/{record_id}")
def update_text_record(record_id: str, body: TextRecordUpdate, request: Request):
    """Verify or correct a translation. Verified records are what
    translation memory prefers, so the next time this text (or a safely
    near-identical one) is translated, the confirmed or corrected version
    is reused instead of asking the AI again."""
    owner = request_owner(request, body.device_id)
    record = _owned_or_404(get_record(record_id), owner, "Record not found")

    updates: dict = {}
    corrected = (body.translated_text or "").strip()
    if corrected and corrected != record.get("translated_text"):
        # Keep what the machine first produced, for comparing later.
        updates["machine_translation"] = record.get("machine_translation") or record.get("translated_text", "")
        updates["translated_text"] = corrected
        updates["edited"] = True
        updates["verified"] = True
    if body.verified is not None and "verified" not in updates:
        updates["verified"] = body.verified
    if not updates:
        return record

    updated = update_record(record_id, updates, device_id=owner)
    if updated is None:
        raise HTTPException(status_code=404, detail="Record not found")
    get_memory().invalidate()  # memory re-reads, picking up the new status
    return updated


@router.delete("/text/{record_id}")
def delete_text_record(record_id: str, request: Request, device_id: Optional[str] = None):
    device_id = request_owner(request, device_id)
    if device_id is None:
        raise HTTPException(status_code=404, detail="Record not found")
    found, audio_filename = delete_record(record_id, device_id=device_id)
    if not found:
        raise HTTPException(status_code=404, detail="Record not found")
    if audio_filename:
        (AUDIO_DIR / audio_filename).unlink(missing_ok=True)
    get_memory().invalidate()  # stop serving the deleted translation
    return {"deleted": True}


@router.delete("/text")
def clear_text_history(request: Request, device_id: Optional[str] = None):
    """Removes every text-channel record (optionally scoped to one device)
    and any audio they reference. Records from OTHER channels (realtime,
    used by translation memory and align_corpus.py) are never touched by
    this, and -- when device_id is given -- neither is another device's
    text history."""
    device_id = request_owner(request, device_id)
    if device_id is None:
        return {"deleted": 0}
    removed_count, removed_audio = clear_channel("text", device_id=device_id)
    for filename in removed_audio:
        (AUDIO_DIR / filename).unlink(missing_ok=True)
    if removed_count:
        get_memory().invalidate()
    return {"deleted": removed_count}


# ------------------------------------------------------------ realtime ----

@router.get("/realtime")
def list_realtime_history(request: Request, limit: int = 50, offset: int = 0, device_id: Optional[str] = None):
    device_id = request_owner(request, device_id)
    if device_id is None:
        return []
    return sessions.list_sessions(limit=limit, offset=offset, device_id=device_id)


@router.get("/realtime/{session_id}")
def get_realtime_session(session_id: str, request: Request, device_id: Optional[str] = None):
    device_id = request_owner(request, device_id)
    return _owned_or_404(sessions.get_session(session_id), device_id, "Session not found")


@router.get("/realtime/{session_id}/audio")
def get_realtime_audio(session_id: str, request: Request, device_id: Optional[str] = None):
    """Serves the WAV file -- used both for in-app <audio> playback and as
    the download the frontend's Share button fetches."""
    device_id = request_owner(request, device_id)
    record = _owned_or_404(sessions.get_session(session_id), device_id, "Audio not found")
    if not record.get("audio_filename"):
        raise HTTPException(status_code=404, detail="Audio not found")

    path = audio_path_for(session_id)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Audio file missing on disk")

    return FileResponse(
        path,
        media_type="audio/wav",
        filename=f"{record.get('title', 'recording')[:40]}.wav",
    )


@router.get("/realtime/{session_id}/export")
def export_realtime_transcript(session_id: str, request: Request, device_id: Optional[str] = None):
    """Plain .txt download of the full turn-by-turn transcript."""
    device_id = request_owner(request, device_id)
    record = _owned_or_404(sessions.get_session(session_id), device_id, "Session not found")

    lines = [
        f"Recording: {record['title']}",
        f"Date: {record.get('started_at', '')}",
        f"Language: {record.get('source_lang', '')} -> {record.get('target_lang', '')}",
        f"Duration: {record.get('duration_seconds', 0):.0f}s",
        "",
    ]
    for turn in record.get("turns", []):
        mins, secs = divmod(int(turn.get("offset_seconds", 0)), 60)
        lines.append(f"[{mins:02d}:{secs:02d}]")
        lines.append(f"  {turn.get('source_text', '')}")
        lines.append(f"  -> {turn.get('translated_text', '')}")
        lines.append("")

    content = "\n".join(lines)
    filename = f"recording-{session_id[:8]}.txt"
    return PlainTextResponse(
        content,
        media_type="text/plain; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.delete("/realtime/{session_id}")
def delete_realtime_session(session_id: str, request: Request, device_id: Optional[str] = None):
    device_id = request_owner(request, device_id)
    if device_id is None or not sessions.delete_session(session_id, device_id=device_id):
        raise HTTPException(status_code=404, detail="Session not found")
    return {"deleted": True}


@router.delete("/realtime")
def clear_realtime_history(request: Request, device_id: Optional[str] = None):
    """Removes every session's metadata and audio (optionally scoped to
    one device, leaving other devices' sessions untouched)."""
    device_id = request_owner(request, device_id)
    if device_id is None:
        return {"deleted": 0}
    removed_count = sessions.clear_all_sessions(device_id=device_id)
    return {"deleted": removed_count}
