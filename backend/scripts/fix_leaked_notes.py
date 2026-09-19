"""One-time cleanup for records affected by the "translator's notes leaked
into the translation" bug (fixed in functions/textFormatter.py).

Since the hardened parse_translation_response() can now correctly
re-split text carrying exactly this bug's signature, this re-parses each
affected record's ALREADY-STORED translated_text (which is all that's on
disk -- the original raw Cohere response before parsing was never saved)
and writes back a corrected version, rather than just deleting the record
outright and losing the actual translation content.

Usage:
    docker exec kd-translate python scripts/fix_leaked_notes.py          # dry run, reports only
    docker exec kd-translate python scripts/fix_leaked_notes.py --apply  # actually fixes them
"""

import sys
sys.path.insert(0, "/app")

from functions.storage import iter_records, delete_record, record_translation  # noqa: E402
from functions.textFormatter import parse_translation_response  # noqa: E402


def main(apply: bool) -> None:
    affected = []

    for record in iter_records():
        if record.get("channel") != "text":
            continue  # this bug only ever affected the text-translation path
        if record.get("translator_notes"):
            continue  # already has real notes -- not one of the corrupted ones

        translated = record.get("translated_text", "")
        fixed_translation, fixed_notes = parse_translation_response(translated)

        if fixed_notes and fixed_translation != translated:
            affected.append((record, fixed_translation, fixed_notes))

    print(f"Found {len(affected)} affected record(s).")

    for record, fixed_translation, fixed_notes in affected[:5]:
        print(f"\n  id={record['id']}")
        print(f"  BEFORE: {record['translated_text'][:100]}...")
        print(f"  AFTER:  {fixed_translation[:100]}...")
        print(f"  notes:  {fixed_notes[:80]}...")

    if len(affected) > 5:
        print(f"\n  ...and {len(affected) - 5} more")

    if not apply:
        print("\nDry run only -- nothing changed. Re-run with --apply to actually fix these.")
        return

    fixed_count = 0
    for record, fixed_translation, fixed_notes in affected:
        found, audio_filename = delete_record(record["id"])
        if not found:
            continue
        record_translation(
            source_text=record["source_text"],
            translated_text=fixed_translation,
            translator_notes=fixed_notes,
            source_lang=record["source_lang"],
            target_lang=record["target_lang"],
            context=record.get("context", "General"),
            channel="text",
            confidence=record.get("confidence"),
            audio_filename=record.get("audio_filename"),
            device_id=record.get("device_id"),
        )
        fixed_count += 1

    print(f"\nFixed {fixed_count} record(s) in place.")
    print("Note: fixed records get a new id and current timestamp (the original")
    print("raw Cohere response, before parsing, was never stored, so this is a")
    print("re-parse-and-replace rather than an edit of the exact original entry).")


if __name__ == "__main__":
    main(apply="--apply" in sys.argv)
