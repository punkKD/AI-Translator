#!/usr/bin/env python3
"""Sync the local translation log to S3, once volume justifies moving off
the NAS. Not needed at all until then -- boto3 is intentionally NOT in
requirements.txt, since this script has no reason to run until you decide
you actually want S3.

Usage:
    pip install boto3 --break-system-packages
    export AWS_ACCESS_KEY_ID=...
    export AWS_SECRET_ACCESS_KEY=...
    python scripts/sync_to_s3.py --bucket my-translate-corpus

Uploads only files that don't already exist at the destination (or whose
size differs), so re-running this regularly (e.g. a weekly cron job) is
cheap -- it won't re-upload the whole history each time.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from functions.storage import DATA_DIR  # noqa: E402


def sync(bucket: str, prefix: str) -> None:
    try:
        import boto3
    except ImportError:
        print("boto3 not installed. Run: pip install boto3 --break-system-packages", file=sys.stderr)
        sys.exit(1)

    s3 = boto3.client("s3")

    if not DATA_DIR.exists():
        print(f"No data directory at {DATA_DIR} yet -- nothing to sync.")
        return

    uploaded = 0
    skipped = 0

    for path in sorted(DATA_DIR.glob("*/*.jsonl")):
        key = f"{prefix.rstrip('/')}/{path.relative_to(DATA_DIR)}"
        local_size = path.stat().st_size

        try:
            head = s3.head_object(Bucket=bucket, Key=key)
            if head["ContentLength"] == local_size:
                skipped += 1
                continue
        except s3.exceptions.ClientError:
            pass  # doesn't exist yet -- upload it

        s3.upload_file(str(path), bucket, key)
        uploaded += 1
        print(f"  uploaded {key}")

    print(f"\nDone. Uploaded {uploaded} file(s), skipped {skipped} already-current file(s).")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--bucket", required=True)
    parser.add_argument("--prefix", default="translations")
    args = parser.parse_args()
    sync(args.bucket, args.prefix)


if __name__ == "__main__":
    main()
