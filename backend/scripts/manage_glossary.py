#!/usr/bin/env python3
"""Manage forced-translation glossary entries from the command line.

Three usage patterns:

1. Pin to ONE specific target language (original behaviour):
    python scripts/manage_glossary.py add \\
        --term 선생님 --translation "The Teacher" \\
        --source-lang ko --target-lang en --context wmd

2. Apply VERBATIM no matter what language you're translating into --
   for a name or title that should stay fixed everywhere (omit --target-lang):
    python scripts/manage_glossary.py add \\
        --term 선생님 --translation "The Teacher" \\
        --source-lang ko --context wmd

3. Apply with a CORRECT translation per target language (repeat --map,
   optionally add --default for languages not explicitly listed):
    python scripts/manage_glossary.py add \\
        --term 선생님 --source-lang ko --context wmd \\
        --map en="The Teacher" --map fr="Le Professeur" --default Teacher

4. Public term, used in EVERY translation (no context):
    python scripts/manage_glossary.py add \\
        --term 김치 --translation "Kimchi" --source-lang ko --scope public

    python scripts/manage_glossary.py list [--scope private|public]
    python scripts/manage_glossary.py remove --id <entry-id>
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from functions import glossary  # noqa: E402


def _parse_map_entries(pairs: list[str]) -> dict[str, str]:
    result = {}
    for pair in pairs or []:
        if "=" not in pair:
            raise argparse.ArgumentTypeError(f'--map value must be "lang=text", got: {pair!r}')
        lang, text = pair.split("=", 1)
        result[lang.strip()] = text
    return result


def cmd_add(args):
    if args.map:
        forced = _parse_map_entries(args.map)
        if args.default:
            forced["default"] = args.default
        if args.translation:
            print("Note: --translation is ignored when --map is given.", file=sys.stderr)
    elif args.translation:
        forced = args.translation
    else:
        print("Provide either --translation (verbatim, any language) or --map (per language).", file=sys.stderr)
        sys.exit(1)

    entry = glossary.add_term(
        term=args.term,
        forced_translation=forced,
        source_lang=args.source_lang,
        target_lang=args.target_lang,  # None (omitted) = applies to any target language
        context=args.context,
        scope=args.scope,
    )

    lang_scope = f'only into "{args.target_lang}"' if args.target_lang else "into ANY target language"
    context_scope = f'only under context "{args.context}"' if args.context else "under ANY context"
    print(f'Added: "{entry["term"]}" -> {entry["forced_translation"]!r}')
    print(f'  {lang_scope}, {context_scope}, {entry["scope"]} glossary')
    print(f'  id: {entry["id"]}')


def cmd_list(args):
    entries = glossary.list_terms(source_lang=args.source_lang, target_lang=args.target_lang, scope=args.scope)
    if not entries:
        print("No glossary entries.")
        return
    for e in entries:
        target = e.get("target_lang") or "any"
        context = e.get("context") or "any"
        print(f'{e["id"]}  [{e["scope"]}, {e["source_lang"]}->{target}, context={context}]  '
              f'"{e["term"]}" -> {e["forced_translation"]!r}')


def cmd_remove(args):
    ok = glossary.remove_term(args.id)
    print("Removed." if ok else "No entry with that id.")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    p_add = sub.add_parser("add", help="Add a forced-translation entry")
    p_add.add_argument("--term", required=True, help="Source-language term, e.g. 선생님")
    p_add.add_argument("--translation", default=None, help='Verbatim forced translation, applies to any target language unless --target-lang is set')
    p_add.add_argument("--map", action="append", default=None, metavar="LANG=TEXT",
                        help='Per-language forced translation, repeatable, e.g. --map en="The Teacher" --map fr="Le Professeur"')
    p_add.add_argument("--default", default=None, help="Fallback text for --map when the target language isn't listed")
    p_add.add_argument("--source-lang", required=True, help="e.g. ko")
    p_add.add_argument("--target-lang", default=None, help="e.g. en. Omit to apply to ANY target language.")
    p_add.add_argument("--context", default=None, help='Restrict to one setting, e.g. "wmd". Omit for any setting.')
    p_add.add_argument("--scope", choices=["private", "public"], default=None,
                       help="private (needs --context; only used when that setting is typed) or public "
                            "(used everywhere). Default: private if --context is given, else public.")
    p_add.set_defaults(func=cmd_add)

    p_list = sub.add_parser("list", help="List glossary entries")
    p_list.add_argument("--source-lang", default=None)
    p_list.add_argument("--target-lang", default=None)
    p_list.add_argument("--scope", choices=["private", "public"], default=None)
    p_list.set_defaults(func=cmd_list)

    p_remove = sub.add_parser("remove", help="Remove an entry by id")
    p_remove.add_argument("--id", required=True)
    p_remove.set_defaults(func=cmd_remove)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
