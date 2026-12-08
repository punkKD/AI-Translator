"""Imports the aligned pairs extracted from storyLetters_full_2018_2026.txt
(see the story-letters-ingestion parser) into the app's real storage
format, so translation memory and align_corpus.py can use them.

Deliberately does NOT touch anything else in the app:
  * Written with channel="imported" -- a value distinct from "text",
    "realtime", "dictation", "image". historyRoutes.py's list endpoints
    already filter strictly to specific channel values (e.g.
    `r.get("channel") == "text"` for the Text History page), so imported
    records are automatically excluded from the History UI with no code
    changes needed elsewhere -- confirmed by reading that filtering logic
    directly rather than assumed.
  * translationMemory.py rebuilds its ENTIRE index from storage.iter_records()
    on first use (see TranslationMemory._ensure_loaded()), and
    align_corpus.py reads the same way with no channel filter -- so simply
    writing correctly-shaped records via record_translation() is enough
    for both to pick this corpus up automatically. No separate "add to
    memory" step needed.

Each pair is written in BOTH directions (source_lang/target_lang swapped),
since a user might translate ko->en OR en->ko through the live app, and
translation memory buckets strictly by (source_lang, target_lang, context)
-- a one-directional import would only ever serve half of the real use.

Context defaults to writing under BOTH "General" (the app's own default
context) and "wmd" (the context established in this project's glossary
work) -- translation memory buckets strictly by (source_lang, target_lang,
context) with no fuzzy cross-context matching, so importing under only one
context would silently never be found by requests using the other. Edit
IMPORT_CONTEXTS below if this content is only ever translated under one
specific context in practice, to avoid the redundant extra records.

Timestamps on imported records are the IMPORT time, not the original
letter's date -- deliberately simplified, since neither translation memory
lookups nor align_corpus.py's training care about timestamp at all; it
only affects which day-file the record physically lands in, which doesn't
need historical accuracy for either consumer.

Usage (run inside the backend container so it can import functions.storage):
    docker exec kd-translate python scripts/import_story_letters.py /app/data/story_pairs.jsonl
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, "/app")  # so `from functions...` resolves inside the container

from functions.storage import record_translation  # noqa: E402

IMPORT_CONTEXTS = ["General", "wmd"]


def main(pairs_path: str) -> None:
    path = Path(pairs_path)
    if not path.exists():
        print(f"File not found: {pairs_path}")
        sys.exit(1)

    written = 0
    skipped_empty = 0

    with open(path, encoding="utf-8") as f:
        for line_num, line in enumerate(f, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                pair = json.loads(line)
            except json.JSONDecodeError:
                print(f"  skipping malformed line {line_num}")
                continue

            lang_a, text_a = pair.get("lang_a"), pair.get("text_a", "").strip()
            lang_b, text_b = pair.get("lang_b"), pair.get("text_b", "").strip()

            if not text_a or not text_b:
                skipped_empty += 1
                continue

            # Written once per context in IMPORT_CONTEXTS, in both
            # directions each time -- translation memory buckets strictly
            # by (source_lang, target_lang, context) with no fuzzy
            # cross-context matching, so a single-context import would
            # only ever be found by requests using that exact context.
            for context in IMPORT_CONTEXTS:
                record_translation(
                    source_text=text_a,
                    translated_text=text_b,
                    source_lang=lang_a,
                    target_lang=lang_b,
                    context=context,
                    channel="imported",
                )
                record_translation(
                    source_text=text_b,
                    translated_text=text_a,
                    source_lang=lang_b,
                    target_lang=lang_a,
                    context=context,
                    channel="imported",
                )
                written += 2

            if written % 500 == 0:
                print(f"  ...{written} records written so far")

    print(f"\nDone. Wrote {written} records ({written // (2 * len(IMPORT_CONTEXTS))} pairs x "
          f"{len(IMPORT_CONTEXTS)} context(s) x 2 directions).")
    if skipped_empty:
        print(f"Skipped {skipped_empty} pairs with empty text on one side.")
    print(f"Contexts used: {IMPORT_CONTEXTS} -- edit IMPORT_CONTEXTS at the top of this")
    print("script if this content is only ever translated under one specific context.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python import_story_letters.py <path-to-story_pairs.jsonl>")
        sys.exit(1)
    main(sys.argv[1])
