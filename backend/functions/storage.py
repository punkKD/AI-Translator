"""Local storage for every translation the app produces.

Each record is one line of JSON, appended to a file partitioned by day:

    /app/data/translations/2026-09/2026-09-17.jsonl

Why JSONL over a database for now:
  * Zero schema migrations -- add a field, old records just don't have it.
  * Trivially readable by the alignment batch job, or by hand.
  * Trivially portable: `aws s3 cp` the whole directory once volume justifies
    moving to S3, no export/import step needed. The date partitioning means
    syncing is just "upload files newer than the last sync".
  * If you later want SQL-style queries, these files import into SQLite or
    Postgres in one `COPY`/pandas call -- nothing here locks you out of that.

Known limitation: file appends are guarded by an in-process lock, which is
correct for a single uvicorn worker (this project's Dockerfile runs one).
If you ever scale to multiple worker processes, this lock stops being
sufficient -- move to SQLite (which handles concurrent writers itself) or a
real database at that point.
"""

import json
import os
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, Optional

DATA_DIR = Path(os.getenv("TRANSLATION_LOG_DIR", "/app/data/translations"))

_write_lock = threading.Lock()


def _day_path(dt: datetime) -> Path:
    month_dir = DATA_DIR / dt.strftime("%Y-%m")
    month_dir.mkdir(parents=True, exist_ok=True)
    return month_dir / f"{dt.strftime('%Y-%m-%d')}.jsonl"


def record_translation(
    *,
    source_text: str,
    translated_text: str,
    translator_notes: str = "",
    source_lang: str,
    target_lang: str,
    context: str = "General",
    channel: str,  # "text" | "realtime" | "dictation" | "image"
    confidence: Optional[float] = None,
    from_memory: bool = False,
    audio_filename: Optional[str] = None,
    device_id: Optional[str] = None,
    verified: bool = False,
    glossary_applied: bool = False,
    from_glossary: bool = False,
    formality: Optional[str] = None,
) -> dict:
    """Append one translation event. Returns the record actually written.

    audio_filename: set when this text translation was produced from a
    dictated (mic) session -- the .wav lives in the same directory realtime
    session audio uses (functions/audioStore.py's AUDIO_DIR), just
    referenced from a text-channel record instead of a session record.

    device_id: which browser/device made this request, used ONLY to scope
    what the History pages display -- NOT used to filter what translation
    memory or align_corpus.py see, which deliberately keep learning from
    every device's data combined. Records from before this field existed
    have device_id=None and won't match any real device's filter, so they
    simply stop appearing in the History UI (the raw data is untouched on
    disk, just no longer surfaced there).
    """
    now = datetime.now(timezone.utc)
    record = {
        "id": str(uuid.uuid4()),
        "timestamp": now.isoformat(),
        "source_text": source_text,
        "translated_text": translated_text,
        "translator_notes": translator_notes,
        "source_lang": source_lang,
        "target_lang": target_lang,
        "context": context,
        "channel": channel,
        "confidence": confidence,
        # True when this was served from the translation memory rather than
        # a fresh API call -- useful for measuring cache hit rate later.
        "from_memory": from_memory,
        "audio_filename": audio_filename,
        "device_id": device_id,
        # True once the user confirmed (or corrected) this translation --
        # translation memory prefers verified entries over raw AI output.
        "verified": verified,
        # A glossary rule shaped this translation. Kept out of translation
        # memory unless verified, so editing/removing the rule later can't
        # leave a stale forced translation being reused.
        "glossary_applied": glossary_applied,
        # Answered straight from the glossary (the whole input was a term).
        "from_glossary": from_glossary,
    }
    if formality:
        # A forced register ("formal"/"casual") -- kept out of translation
        # memory so it never answers a request that didn't ask for it.
        record["formality"] = formality

    line = json.dumps(record, ensure_ascii=False) + "\n"

    with _write_lock:
        path = _day_path(now)
        with open(path, "a", encoding="utf-8") as f:
            f.write(line)

    return record


def iter_records(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> Iterator[dict]:
    """Yield every stored record, optionally bounded by "YYYY-MM-DD" dates.

    Used by the alignment batch job and any future analysis script. Skips
    malformed lines rather than crashing the whole read, since this is
    accumulated over time and a single truncated write shouldn't lose
    everything after it.
    """
    if not DATA_DIR.exists():
        return

    for path in sorted(DATA_DIR.glob("*/*.jsonl")):
        file_date = path.stem  # "2026-09-17"
        if start_date and file_date < start_date:
            continue
        if end_date and file_date > end_date:
            continue

        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    yield json.loads(line)
                except json.JSONDecodeError:
                    continue


def count_records() -> int:
    """Quick corpus-size check, e.g. to decide if alignment is worth running."""
    return sum(1 for _ in iter_records())


def _rewrite_filtered(predicate) -> tuple[int, list[str]]:
    """Shared machinery for clear_channel() and delete_record(): walk every
    stored day-file, drop any record where predicate(record) is True,
    rewrite the file with what's left (or delete it if nothing's left).

    Returns (removed_count, removed_audio_filenames) so callers can also
    clean up any WAV files those removed records referenced -- otherwise
    a cleared dictation record's audio would linger on disk forever with
    nothing left pointing to it.
    """
    removed_count = 0
    removed_audio: list[str] = []

    if not DATA_DIR.exists():
        return 0, []

    with _write_lock:
        for path in list(DATA_DIR.glob("*/*.jsonl")):
            kept_lines = []
            changed = False

            with open(path, encoding="utf-8") as f:
                for line in f:
                    stripped = line.strip()
                    if not stripped:
                        continue
                    try:
                        record = json.loads(stripped)
                    except json.JSONDecodeError:
                        kept_lines.append(line if line.endswith("\n") else line + "\n")
                        continue

                    if predicate(record):
                        changed = True
                        removed_count += 1
                        if record.get("audio_filename"):
                            removed_audio.append(record["audio_filename"])
                    else:
                        kept_lines.append(stripped + "\n")

            if not changed:
                continue

            if kept_lines:
                with open(path, "w", encoding="utf-8") as f:
                    f.writelines(kept_lines)
            else:
                path.unlink()

    return removed_count, removed_audio


def clear_channel(channel: str, device_id: Optional[str] = None) -> tuple[int, list[str]]:
    """Remove every record with this channel (e.g. "text"), leaving records
    from OTHER channels untouched.

    This matters because the same log backs two different things: the
    per-channel History pages, AND the corpus translation memory and
    align_corpus.py read from (across ALL channels). "Clear text history"
    should not silently also wipe realtime-channel data feeding those --
    only records matching the given channel are ever removed.

    device_id, if given, additionally scopes this to ONE device's records
    within that channel -- clearing your own history never touches another
    device's, even though they share the same underlying channel and files.

    Returns (removed_count, removed_audio_filenames) -- the caller is
    responsible for actually deleting those audio files, since this module
    doesn't import audioStore.py to avoid a circular dependency.
    """
    if device_id is not None:
        return _rewrite_filtered(
            lambda r: r.get("channel") == channel and r.get("device_id") == device_id
        )
    return _rewrite_filtered(lambda r: r.get("channel") == channel)


def get_record(record_id: str) -> Optional[dict]:
    """Fetch one record by id, regardless of owner. Callers that need to
    enforce per-device access should check the returned record's
    "device_id" field themselves against the requester's own id."""
    return next((r for r in iter_records() if r.get("id") == record_id), None)


def update_record(record_id: str, updates: dict, device_id: Optional[str] = None) -> Optional[dict]:
    """Applies updates to one record in place (rewriting its day-file).
    Returns the updated record, or None if it doesn't exist or -- when
    device_id is given -- belongs to a different device."""
    if not DATA_DIR.exists():
        return None

    with _write_lock:
        for path in DATA_DIR.glob("*/*.jsonl"):
            lines = path.read_text(encoding="utf-8").splitlines()
            for i, line in enumerate(lines):
                if record_id not in line:
                    continue
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if record.get("id") != record_id:
                    continue
                if device_id is not None and record.get("device_id") != device_id:
                    return None
                record.update(updates)
                lines[i] = json.dumps(record, ensure_ascii=False)
                path.write_text("\n".join(lines) + "\n", encoding="utf-8")
                return record
    return None


def delete_record(record_id: str, device_id: Optional[str] = None) -> tuple[bool, Optional[str]]:
    """Remove a single record by id. Returns (found, audio_filename) -- the
    caller deletes the audio file itself, same reasoning as clear_channel.

    device_id, if given, must match the record's own device_id for the
    delete to happen -- attempting to delete a record that exists but
    belongs to a different device is treated identically to "not found"
    (found=False), rather than leaking a distinguishable "exists but isn't
    yours" response.
    """
    if device_id is not None:
        predicate = lambda r: r.get("id") == record_id and r.get("device_id") == device_id
    else:
        predicate = lambda r: r.get("id") == record_id

    removed_count, removed_audio = _rewrite_filtered(predicate)
    if removed_count == 0:
        return False, None
    return True, (removed_audio[0] if removed_audio else None)


def reassign_owner(old_device_id: str, new_owner: str) -> int:
    """Moves every record made by one device to another owner (a phone's
    history going into an account at login). Returns how many moved."""
    moved = 0
    if not DATA_DIR.exists() or not old_device_id:
        return 0
    with _write_lock:
        for path in DATA_DIR.glob("*/*.jsonl"):
            lines = path.read_text(encoding="utf-8").splitlines()
            changed = False
            for i, line in enumerate(lines):
                if old_device_id not in line:
                    continue
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if record.get("device_id") == old_device_id:
                    record["device_id"] = new_owner
                    lines[i] = json.dumps(record, ensure_ascii=False)
                    changed = True
                    moved += 1
            if changed:
                path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return moved
