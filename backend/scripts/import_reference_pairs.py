"""Imports your own translated pairs (reference pairs) into the app's
storage, so translation memory, similar examples and align_corpus.py can
use them.

Input: a JSONL file, one pair per line:
    {"lang_a": "ko", "text_a": "...", "lang_b": "en", "text_b": "..."}

Deliberately does NOT touch anything else in the app:
  * Written with channel="imported" -- a value distinct from "text",
    "realtime", "dictation", "image". historyRoutes.py's list endpoints
    filter strictly to specific channel values, so imported records never
    show up in anyone's History.
  * translationMemory.py rebuilds its index from storage.iter_records() on
    first use, and align_corpus.py reads the same way, so writing
    correctly-shaped records via record_translation() is enough for both
    to pick them up. No separate "add to memory" step.

Each pair is written in BOTH directions, since translation memory buckets
strictly by (source_lang, target_lang, context) and a one-directional
import would only ever serve half of the real use.

Written only under the settings in EXAMPLE_CONTEXTS from .env (or
--contexts): reference pairs are usually private material, so they should
only answer or inform translations made under your own custom setting --
never "General". They feed both translation memory (near-identical reuse)
and the similar-examples index (functions/examples.py).

Safe to re-run: pairs already imported (same text, direction and
setting) are skipped, so importing an updated file only adds the new ones.

Timestamps on imported records are the import time; neither translation
memory nor align_corpus.py uses them.

Usage (inside the backend container, which has .env loaded):
    docker exec kd-translate python scripts/import_reference_pairs.py /app/data/reference_pairs.jsonl
    docker exec kd-translate python scripts/import_reference_pairs.py FILE --contexts myorg
"""

import argparse
import json
import sys
from pathlib import Path

# Resolves `functions` both inside the container (/app) and from a checkout.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from functions.storage import record_translation, iter_records  # noqa: E402
import os  # noqa: E402

# Your own custom setting(s), from .env -- never written in the code.
IMPORT_CONTEXTS = [c.strip() for c in os.getenv("EXAMPLE_CONTEXTS", "").split(",") if c.strip()]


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
    parser = argparse.ArgumentParser(description="Import reference pairs into translation storage.")
    parser.add_argument("pairs_path")
    parser.add_argument("--contexts", default=",".join(IMPORT_CONTEXTS),
                        help="comma-separated settings to import under (default: EXAMPLE_CONTEXTS from .env)")
    args = parser.parse_args()
    chosen = [c.strip() for c in args.contexts.split(",") if c.strip()]
    if not chosen:
        print("No setting to import under: set EXAMPLE_CONTEXTS in .env, or pass --contexts.")
        sys.exit(1)
    main(args.pairs_path, chosen)
