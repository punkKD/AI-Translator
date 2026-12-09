"""Realtime session metadata: one JSON file per recording session.

Different storage shape than storage.py's translation log on purpose. The
translation log is append-only -- write once, never touched again. A
session is the opposite: it's built up incrementally while the recording is
in progress (turns arrive one at a time over several minutes) and finalized
once at the end with a duration and title. That mutability is why this is
one-file-per-session rather than another JSONL stream -- rewriting a whole
day's JSONL file every time a single turn arrives would be wasteful and
risk corrupting other sessions' records sharing that file.

Layout:
    /app/data/sessions/2026-09/<session_id>.json

Each file:
    {
      "id": "...",
      "started_at": "...", "ended_at": "...", "duration_seconds": 127.4,
      "source_lang": "ko", "target_lang": "en", "context": "General",
      "device_id": "...",
      "title": "first ~60 chars of the first turn's source text",
      "turns": [
        {"id": 1, "offset_seconds": 2.1, "source_text": "...",
         "translated_text": "...", "detected_lang": "ko"},
        ...
      ]
    }

device_id scopes which device's History page a session shows up on -- see
storage.py's record_translation() docstring for the same reasoning
(scoping is a display concern for History pages only; nothing else in the
app reads per-session device ownership).
"""

import json
import os
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

SESSIONS_DIR = Path(os.getenv("SESSIONS_DIR", "/app/data/sessions"))

_lock = threading.Lock()


def new_session_id() -> str:
    return str(uuid.uuid4())


def _month_dir(dt: datetime) -> Path:
    d = SESSIONS_DIR / dt.strftime("%Y-%m")
    d.mkdir(parents=True, exist_ok=True)
    return d


def _find_path(session_id: str) -> Optional[Path]:
    if not SESSIONS_DIR.exists():
        return None
    matches = list(SESSIONS_DIR.glob(f"*/{session_id}.json"))
    return matches[0] if matches else None


class Session:
    """In-memory accumulator for one active recording. Call add_turn() as
    turns arrive, then finalize() once when the connection closes."""

    def __init__(
        self,
        source_lang: str,
        target_lang: str,
        context: str,
        device_id: Optional[str] = None,
    ) -> None:
        self.id = new_session_id()
        self.started_at = datetime.now(timezone.utc)
        self.source_lang = source_lang
        self.target_lang = target_lang
        self.context = context
        self.device_id = device_id
        self.turns: list[dict] = []

    def add_or_replace_turn(
        self,
        turn_id: int,
        offset_seconds: float,
        source_text: str,
        translated_text: str,
        detected_lang: str,
    ) -> None:
        """Interim (10s-mark) updates replace the same turn id in place,
        mirroring how the frontend already merges turns by id."""
        for turn in self.turns:
            if turn["id"] == turn_id:
                turn.update(
                    source_text=source_text,
                    translated_text=translated_text,
                    detected_lang=detected_lang,
                )
                return

        self.turns.append(
            {
                "id": turn_id,
                "offset_seconds": round(offset_seconds, 2),
                "source_text": source_text,
                "translated_text": translated_text,
                "detected_lang": detected_lang,
            }
        )

    def _title(self) -> str:
        if not self.turns:
            return "Untitled recording"
        first_text = self.turns[0]["source_text"].strip()
        return first_text[:60] + ("…" if len(first_text) > 60 else "")

    def finalize(self, duration_seconds: float, audio_filename: Optional[str]) -> Optional[dict]:
        """Write the session to disk. Returns the saved record, or None if
        there was nothing worth keeping (e.g. mic opened and closed with no
        speech captured at all)."""
        if not self.turns:
            return None

        ended_at = datetime.now(timezone.utc)
        record = {
            "id": self.id,
            "started_at": self.started_at.isoformat(),
            "ended_at": ended_at.isoformat(),
            "duration_seconds": round(duration_seconds, 2),
            "source_lang": self.source_lang,
            "target_lang": self.target_lang,
            "context": self.context,
            "device_id": self.device_id,
            "title": self._title(),
            "audio_filename": audio_filename,
            "turns": self.turns,
        }

        with _lock:
            path = _month_dir(self.started_at) / f"{self.id}.json"
            path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")

        return record


def list_sessions(limit: int = 50, offset: int = 0, device_id: Optional[str] = None) -> list[dict]:
    """Newest-first summaries (no turn detail) for the history list view.

    device_id, if given, only returns sessions owned by that device --
    matching storage.py's record-level scoping for the same reason.
    """
    if not SESSIONS_DIR.exists():
        return []

    paths = sorted(SESSIONS_DIR.glob("*/*.json"), reverse=True)
    summaries = []

    for path in paths:
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue

        if device_id is not None and record.get("device_id") != device_id:
            continue

        summaries.append(
            {
                "id": record["id"],
                "title": record["title"],
                "started_at": record["started_at"],
                "duration_seconds": record["duration_seconds"],
                "source_lang": record["source_lang"],
                "target_lang": record["target_lang"],
                "context": record.get("context", "General"),
                "turn_count": len(record.get("turns", [])),
                "has_audio": bool(record.get("audio_filename")),
            }
        )

    return summaries[offset : offset + limit]


def get_session(session_id: str) -> Optional[dict]:
    """Full detail including every turn, for the session detail page.
    Ownership (device_id) is NOT enforced here -- callers that need to
    restrict access should check the returned record's "device_id" field
    against the requester's own id, same pattern as storage.get_record().
    """
    path = _find_path(session_id)
    if path is None:
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def delete_session(session_id: str, device_id: Optional[str] = None) -> bool:
    """Removes both the metadata file and its audio, if present.

    device_id, if given, must match the session's own device_id -- a
    session belonging to a different device is treated as not found,
    identical to storage.delete_record()'s ownership check.
    """
    path = _find_path(session_id)
    if path is None:
        return False

    record = get_session(session_id)

    if device_id is not None and (record is None or record.get("device_id") != device_id):
        return False

    path.unlink()

    if record and record.get("audio_filename"):
        from functions.audioStore import audio_path_for

        audio_path_for(session_id).unlink(missing_ok=True)

    return True


def clear_sessions_where(predicate) -> int:
    """Removes every session whose record matches predicate(record), with
    its audio. Unreadable files are left alone. Returns how many went."""
    from functions.audioStore import audio_path_for

    if not SESSIONS_DIR.exists():
        return 0

    count = 0
    for path in list(SESSIONS_DIR.glob("*/*.json")):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        if not predicate(record):
            continue
        path.unlink(missing_ok=True)
        if record.get("audio_filename"):
            audio_path_for(record.get("id") or path.stem).unlink(missing_ok=True)
        count += 1
    return count


def clear_all_sessions(device_id: Optional[str] = None) -> int:
    """Removes every session's metadata AND audio. Returns how many were
    removed. Each session already lives in its own file (unlike the
    append-only translation log), so this is just deleting every file
    under SESSIONS_DIR plus the audio each one references.

    device_id, if given, only removes sessions owned by that device --
    other devices' sessions are left completely untouched.
    """
    from functions.audioStore import audio_path_for

    if not SESSIONS_DIR.exists():
        return 0

    count = 0
    for path in list(SESSIONS_DIR.glob("*/*.json")):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            record = None

        if device_id is not None and (record is None or record.get("device_id") != device_id):
            continue

        session_id = record["id"] if record else path.stem
        path.unlink()

        if record and record.get("audio_filename"):
            audio_path_for(session_id).unlink(missing_ok=True)

        count += 1

    return count


def reassign_sessions(old_device_id: str, new_owner: str) -> int:
    """Moves one device's sessions to another owner (see storage.reassign_owner)."""
    if not SESSIONS_DIR.exists() or not old_device_id:
        return 0
    moved = 0
    for path in SESSIONS_DIR.glob("*/*.json"):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        if record.get("device_id") == old_device_id:
            record["device_id"] = new_owner
            path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
            moved += 1
    return moved
