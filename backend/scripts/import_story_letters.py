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

Written under the "wmd" setting only (override with --contexts): the
story pairs are private material, so they should only ever answer or
inform translations made under that setting -- never "General". They
feed both translation memory (near-identical reuse) and the similar-
examples index (functions/examples.py).

Safe to re-run: pairs already imported (same text, direction and
setting) are skipped, so importing an updated file only adds the new ones.

Timestamps on imported records are the IMPORT time, not the original
letter's date -- deliberately simplified, since neither translation memory
lookups nor align_corpus.py's training care about timestamp at all; it
only affects which day-file the record physically lands in, which doesn't
need historical accuracy for either consumer.

Usage (run inside the backend container so it can import functions.storage):
    docker exec kd-translate python scripts/import_story_letters.py /app/data/story_pairs_paragraphs.jsonl
    docker exec kd-translate python scripts/import_story_letters.py FILE --contexts wmd,General
"""

import argparse
import json
import sys
from pathlib import Path

# Resolves `functions` both inside the container (/app) and from a checkout.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from functions.storage import record_translation, iter_records  # noqa: E402

IMPORT_CONTEXTS = ["wmd"]


def _key(source_text: str, source_lang: str, target_lang: str, context: str) -> tuple:
    return (" ".join(source_text.split()), source_lang, target_lang, context)


def main(pairs_path: str, contexts: list[str] = IMPORT_CONTEXTS) -> None:
    IMPORT_CONTEXTS = contexts  # noqa: N806 -- the loop below reads this name
    existing = {
        _key(r.get("source_text", ""), r.get("source_lang", ""), r.get("target_lang", ""), r.get("context", ""))
        for r in iter_records() if r.get("channel") == "imported"
    }
    skipped_existing = 0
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
                if _key(text_a, lang_a, lang_b, context) in existing:
                    skipped_existing += 2
                    continue
                existing.add(_key(text_a, lang_a, lang_b, context))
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
    if skipped_existing:
        print(f"Skipped {skipped_existing} records already imported earlier.")
    if skipped_empty:
        print(f"Skipped {skipped_empty} pairs with empty text on one side.")
    print(f"Contexts used: {IMPORT_CONTEXTS}")
    print("Restart the app (docker compose restart kd-translate) so translation memory reloads.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Import aligned story pairs into translation storage.")
    parser.add_argument("pairs_path")
    parser.add_argument("--contexts", default=",".join(IMPORT_CONTEXTS),
                        help="comma-separated settings to import under (default: wmd)")
    args = parser.parse_args()
    main(args.pairs_path, [c.strip() for c in args.contexts.split(",") if c.strip()])
