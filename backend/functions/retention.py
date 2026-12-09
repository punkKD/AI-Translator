"""How long people's data is kept, and deleting it on request.

HISTORY_KEEP_DAYS in .env sets how many days translations, live-speech
transcripts, voice recordings and photos are kept. Anything older is
deleted when the app starts and then every few hours. 0 (the default)
keeps everything until someone deletes it.

delete_device_data() is the "Delete all my data" button: every record,
session and recording made from one device.

The glossary, its example pairs and the dish cache aren't personal data
and are never touched here.
"""

import asyncio
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from functions import sessions, storage
from functions.audioStore import AUDIO_DIR
from functions.imageStore import IMAGE_DIR

SWEEP_EVERY_SECONDS = 6 * 60 * 60


def keep_days() -> int:
    try:
        return max(0, int(os.getenv("HISTORY_KEEP_DAYS", "0")))
    except ValueError:
        return 0


def _forget_in_memory() -> None:
    # Translation memory reads the same log; make it stop serving what's gone.
    from functions.translationMemory import get_memory

    get_memory().invalidate()


def _delete_audio(filenames) -> None:
    for name in filenames:
        if name:
            (AUDIO_DIR / Path(name).name).unlink(missing_ok=True)


def _delete_old_files(directory: Path, cutoff_ts: float) -> int:
    if not directory.exists():
        return 0
    removed = 0
    for path in directory.iterdir():
        try:
            if path.is_file() and path.stat().st_mtime < cutoff_ts:
                path.unlink()
                removed += 1
        except OSError:
            continue
    return removed


def purge_older_than(days: int, now: datetime | None = None) -> dict:
    """Deletes everything made more than `days` days ago."""
    if days <= 0:
        return {"records": 0, "sessions": 0, "files": 0}
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(days=days)
    cutoff_iso = cutoff.isoformat()

    records, audio = storage._rewrite_filtered(lambda r: (r.get("timestamp") or "") < cutoff_iso)
    _delete_audio(audio)
    if records:
        _forget_in_memory()

    old_sessions = sessions.clear_sessions_where(lambda r: (r.get("started_at") or "") < cutoff_iso)

    # Recordings and photos nothing points to any more (a dictation clip
    # that was never translated, photos from older versions of the app).
    files = _delete_old_files(AUDIO_DIR, cutoff.timestamp()) + _delete_old_files(IMAGE_DIR, cutoff.timestamp())
    return {"records": records, "sessions": old_sessions, "files": files}


def delete_device_data(device_id: str) -> dict:
    """Everything stored for one device: translations in every channel,
    their recordings, and live-speech sessions with their audio."""
    records, audio = storage._rewrite_filtered(lambda r: r.get("device_id") == device_id)
    _delete_audio(audio)
    if records:
        _forget_in_memory()
    removed_sessions = sessions.clear_all_sessions(device_id=device_id)
    return {"records": records, "sessions": removed_sessions}


async def sweep_forever() -> None:
    """Background task started with the app."""
    while True:
        days = keep_days()
        if days:
            try:
                result = await asyncio.to_thread(purge_older_than, days)
                if any(result.values()):
                    print(f"Retention: removed data older than {days} days: {result}")
            except Exception as e:  # never let a bad file stop the app
                print(f"Retention sweep failed: {e}")
        await asyncio.sleep(SWEEP_EVERY_SECONDS)


def move_device_data(device_id: str, owner: str) -> int:
    """A phone's guest history becomes the account's when its owner logs in."""
    moved = storage.reassign_owner(device_id, owner) + sessions.reassign_sessions(device_id, owner)
    if moved:
        _forget_in_memory()
    return moved
