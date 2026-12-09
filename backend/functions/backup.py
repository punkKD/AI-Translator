"""Automatic backups of the data folder.

The glossaries, reference pairs, History and caches live only in data/ on the
server (never in git), so this keeps dated copies of it:

  - one snapshot a day, made by the app itself (no cron needed): when it
    starts, and then whenever the newest snapshot is a day old
  - each snapshot is a .tar.gz in /app/backups in the container: on the
    NAS that's ./backups next to docker-compose.yml, unless BACKUP_DIR in
    .env points somewhere else, e.g. another drive
  - kept: the last BACKUP_KEEP_DAYS days, plus the first snapshot of each
    of the last BACKUP_KEEP_MONTHS months. BACKUP_KEEP_DAYS=0 switches
    backups off
  - voice recordings are left out unless BACKUP_RECORDINGS=1: they're
    large, and each snapshot is a full copy

Every snapshot is checked after it's written (it decompresses, and every
file is in it at full size) and only gets its final name once it passes,
so a half-written or broken file never looks like a backup.

Files are read while holding the same locks the app uses to write them,
so a glossary edit or new translation can't land halfway through a copy.

Make one now:     docker exec kd-translate python -m functions.backup
Restore:          ./restore.sh backups/<file>.tar.gz   (see DEPLOY.md)
"""

import asyncio
import io
import json
import logging
import os
import tarfile
import time
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path

from functions import dishStore, glossary, sessions, storage

logger = logging.getLogger(__name__)

DATA_ROOT = storage.DATA_DIR.parent  # /app/data
PREFIX = "kd-translate-"
SUFFIX = ".tar.gz"
EVERY_SECONDS = 24 * 60 * 60
CHECK_EVERY_SECONDS = 60 * 60
RECORDING_DIRS = {"audio", "images"}


def _int_env(name: str, default: int) -> int:
    try:
        return max(0, int(os.getenv(name, str(default))))
    except ValueError:
        return default


def backup_dir() -> Path:
    # Not BACKUP_DIR: that's the NAS-side folder, which docker-compose.yml
    # mounts here (and which the container also sees, via env_file).
    return Path(os.getenv("BACKUP_CONTAINER_DIR", "/app/backups"))


def keep_days() -> int:
    return _int_env("BACKUP_KEEP_DAYS", 14)


def keep_months() -> int:
    return _int_env("BACKUP_KEEP_MONTHS", 6)


def include_recordings() -> bool:
    return os.getenv("BACKUP_RECORDINGS", "0").strip().lower() in ("1", "true", "yes", "on")


def _files_to_copy(root: Path, recordings: bool) -> list[Path]:
    files = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(root)
        if rel.as_posix() == "backup-manifest.json":
            continue  # left over from a restore; each backup writes its own
        if not recordings and rel.parts[0] in RECORDING_DIRS:
            continue
        files.append(path)
    return files


def _read_all(root: Path, files: list[Path]) -> dict[str, bytes]:
    """Every file's bytes, read while no part of the app is writing."""
    contents = {}
    with ExitStack() as stack:
        for lock in (storage._write_lock, glossary._lock, sessions._lock, dishStore._lock):
            stack.enter_context(lock)
        for path in files:
            if path.suffix == ".wav":
                continue  # large; written in one go at the end of a session, read below
            try:
                contents[path.relative_to(root).as_posix()] = path.read_bytes()
            except FileNotFoundError:
                pass  # deleted between listing and reading
    return contents


def _snapshot_name(now: datetime) -> str:
    return f"{PREFIX}{now.strftime('%Y-%m-%d_%H%M%S')}{SUFFIX}"


def _time_of(path: Path) -> datetime | None:
    stamp = path.name[len(PREFIX):-len(SUFFIX)]
    try:
        return datetime.strptime(stamp, "%Y-%m-%d_%H%M%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def list_backups(directory: Path | None = None) -> list[tuple[datetime, Path]]:
    """Finished snapshots, oldest first."""
    directory = directory or backup_dir()
    if not directory.exists():
        return []
    found = []
    for path in directory.glob(f"{PREFIX}*{SUFFIX}"):
        when = _time_of(path)
        if when:
            found.append((when, path))
    return sorted(found)


def verify(path: Path, expected: dict | None = None) -> dict:
    """Open a snapshot and check it: it decompresses (gzip checks every
    byte), and every file the manifest lists is there at its full size.
    Returns the manifest; raises if anything is off."""
    sizes = {}
    manifest = None
    with tarfile.open(path, "r:gz") as tar:
        for member in tar:
            if not member.isfile():
                continue
            data = tar.extractfile(member).read()
            if member.name == "data/backup-manifest.json":
                manifest = json.loads(data)
            else:
                sizes[member.name[len("data/"):]] = len(data)
    if manifest is None:
        raise ValueError("no manifest in the backup")
    wrong = [n for n, size in manifest["files"].items() if sizes.get(n) != size]
    if wrong:
        raise ValueError(f"{len(wrong)} files missing or cut short, e.g. {wrong[0]}")
    if expected is not None and manifest != expected:
        raise ValueError("the backup doesn't match what was written")
    return manifest


def make_backup(now: datetime | None = None, directory: Path | None = None,
                root: Path | None = None, recordings: bool | None = None) -> Path:
    """Write, check and keep one snapshot. Returns its path."""
    now = now or datetime.now(timezone.utc)
    directory = directory or backup_dir()
    root = root or DATA_ROOT
    recordings = include_recordings() if recordings is None else recordings
    directory.mkdir(parents=True, exist_ok=True)

    files = _files_to_copy(root, recordings)
    contents = _read_all(root, files)
    wavs = [p for p in files if p.suffix == ".wav"]

    wavs = [p for p in wavs if p.exists()]
    files_listed = {name: len(data) for name, data in contents.items()}
    files_listed.update({p.relative_to(root).as_posix(): p.stat().st_size for p in wavs})
    manifest = {
        "made_at": now.isoformat(),
        "recordings_included": recordings,
        "files": dict(sorted(files_listed.items())),
    }
    final = directory / _snapshot_name(now)
    partial = final.with_name(final.name + ".partial")
    started = time.monotonic()
    try:
        with tarfile.open(partial, "w:gz", compresslevel=6) as tar:
            def add(name: str, data: bytes) -> None:
                info = tarfile.TarInfo(f"data/{name}")
                info.size = len(data)
                info.mtime = int(now.timestamp())
                tar.addfile(info, io.BytesIO(data))

            for name, data in contents.items():
                add(name, data)
            for path in wavs:
                tar.add(path, arcname=f"data/{path.relative_to(root).as_posix()}")
            add("backup-manifest.json", json.dumps(manifest, indent=2).encode())
        verify(partial, manifest)
        os.replace(partial, final)
    except BaseException:
        partial.unlink(missing_ok=True)
        raise
    # print, not logger.info: uvicorn only shows warnings from app loggers.
    print(f"Backup {final.name}: {len(manifest['files'])} files, "
          f"{final.stat().st_size / 1e6:.1f} MB, {time.monotonic() - started:.1f}s", flush=True)
    return final


def prune(now: datetime | None = None, directory: Path | None = None) -> list[Path]:
    """Delete snapshots outside the keep rules. Returns what was deleted."""
    now = now or datetime.now(timezone.utc)
    backups = list_backups(directory)
    keep = set()
    for when, path in backups:
        if (now - when).total_seconds() < keep_days() * 86400:
            keep.add(path)
    # The first snapshot of each of the last BACKUP_KEEP_MONTHS months.
    months_wanted = set()
    y, m = now.year, now.month
    for _ in range(keep_months()):
        months_wanted.add((y, m))
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    first_of_month = {}
    for when, path in backups:
        first_of_month.setdefault((when.year, when.month), path)
    keep.update(p for ym, p in first_of_month.items() if ym in months_wanted)
    if backups:
        keep.add(backups[-1][1])  # never delete the newest, whatever the settings

    deleted = []
    for _, path in backups:
        if path not in keep:
            path.unlink(missing_ok=True)
            deleted.append(path)
    # Leftovers from a backup interrupted by a restart.
    for partial in (directory or backup_dir()).glob(f"{PREFIX}*.partial"):
        if time.time() - partial.stat().st_mtime > 3600:
            partial.unlink(missing_ok=True)
    return deleted


def backup_if_due(now: datetime | None = None) -> Path | None:
    if keep_days() == 0:
        return None
    now = now or datetime.now(timezone.utc)
    backups = list_backups()
    if backups and (now - backups[-1][0]).total_seconds() < EVERY_SECONDS - CHECK_EVERY_SECONDS / 2:
        return None
    path = make_backup(now)
    prune(now)
    return path


def status() -> dict:
    backups = list_backups()
    return {
        "enabled": keep_days() > 0,
        "count": len(backups),
        "newest": backups[-1][0].isoformat() if backups else None,
        "total_mb": round(sum(p.stat().st_size for _, p in backups) / 1e6, 1),
    }


async def backup_forever() -> None:
    """Run from the app's lifespan: a snapshot when due, checked hourly."""
    while True:
        try:
            await asyncio.to_thread(backup_if_due)
        except Exception:
            logger.exception("backup failed; will try again in an hour")
        await asyncio.sleep(CHECK_EVERY_SECONDS)


if __name__ == "__main__":
    made = make_backup()
    gone = prune()
    print(f"Backup written: {made}")
    if gone:
        print(f"Removed {len(gone)} old backups.")
