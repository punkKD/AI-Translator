"""Glossary: forced translations for specific terms.

Unlike the translation memory (which reuses whatever the model happened to
produce before), a glossary entry is authored by you, deliberately, and
overrides the model for as long as the entry exists -- e.g. "선생님 should
ALWAYS come out as 'The Teacher', no matter what else is going on in the
sentence, but only when the setting is the custom context 'wmd'."

Why this isn't a simple find-and-replace on the translated text
-----------------------------------------------------------------
Glossary matches are turned into an explicit instruction injected
into the prompt BEFORE translation happens: "You must translate X as Y,
build correct grammar around it." This lets the model do what it's actually
good at (fitting a fixed anchor into natural sentence structure) rather than
us trying to graft text onto its output afterward.

Target language: two different things people mean by "apply to any language"
-------------------------------------------------------------------------------
An entry's `target_lang` can be a specific code ("en"), or None (a wildcard
-- the rule fires no matter what you're translating INTO). Independently,
`forced_translation` can be:
  * a plain string -- rendered VERBATIM regardless of target language. Use
    this for something that should stay fixed no matter what -- a brand
    name, a stylistic choice you want preserved unchanged even inside a
    French or Japanese sentence.
  * a dict of {target_lang_code: text}, with an optional "default" key --
    resolved to the entry for the CURRENT target language at match time, so
    each language gets its own correct rendering ("en": "The Teacher",
    "fr": "Le Professeur", "default": "Teacher" for anything not listed).
    If there's no entry for the requested language and no "default", the
    rule simply doesn't fire for that language rather than forcing empty
    or wrong text.

Two glossaries: private and public
----------------------------------
  * PRIVATE (GLOSSARY_PRIVATE_PATH, default /app/data/glossary.json) --
    organisation-specific terminology. Every private entry is scoped to a
    context (e.g. "wmd") and ONLY applies when that setting is typed. An
    entry with no context is ignored here, so a private rule can never leak
    into ordinary translations.
  * PUBLIC (GLOSSARY_PUBLIC_PATH, default /app/data/glossary.public.json) --
    general terminology. An entry with no context applies to every
    translation; one with a context applies only under that setting.

So a "wmd" translation uses the wmd private entries AND the public ones,
while an ordinary translation uses the public ones only. When both define
the same term, the more specific one wins: private, then a public entry
scoped to this context, then a general public entry.

Both are plain JSON files (not JSONL like the translation log) because
entries are edited and removed, not just appended. Neither is in git.
"""

import json
import os
import re
import threading
import uuid
from pathlib import Path
from typing import Optional, Union

from functions.storage import DATA_DIR

PRIVATE_PATH = Path(os.getenv("GLOSSARY_PRIVATE_PATH", str(DATA_DIR.parent / "glossary.json")))
PUBLIC_PATH = Path(os.getenv("GLOSSARY_PUBLIC_PATH", str(DATA_DIR.parent / "glossary.public.json")))
GLOSSARY_PATH = PRIVATE_PATH  # backward-compatible name

SCOPES = {"private": PRIVATE_PATH, "public": PUBLIC_PATH}

_lock = threading.Lock()

ForcedTranslation = Union[str, dict[str, str]]


def _load_file(path: Path) -> list[dict]:
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except json.JSONDecodeError:
        return []


def _load(scope: Optional[str] = None) -> list[dict]:
    """Entries from one glossary, or both (scope=None), each tagged with
    its "scope". Private entries without a context are dropped: a private
    rule must name the setting it belongs to."""
    entries = []
    for name, path in SCOPES.items():
        if scope and name != scope:
            continue
        for e in _load_file(path):
            if name == "private" and not (e.get("context") or "").strip():
                continue
            entries.append({**e, "scope": name})
    return entries


def _save(entries: list[dict], scope: str) -> None:
    path = SCOPES[scope]
    path.parent.mkdir(parents=True, exist_ok=True)
    clean = [{k: v for k, v in e.items() if k != "scope"} for e in entries]
    path.write_text(json.dumps(clean, ensure_ascii=False, indent=2), encoding="utf-8")


def add_term(
    term: str,
    forced_translation: ForcedTranslation,
    source_lang: str,
    target_lang: Optional[str] = None,
    context: Optional[str] = None,
    scope: Optional[str] = None,
) -> dict:
    """target_lang=None (the default) means the rule applies no matter what
    language you're translating INTO -- pass a specific code (e.g. "en") to
    restrict it to just that one target language, as in the original example.

    context=None means the rule applies under ANY setting. Pass a specific
    string (e.g. "wmd") to restrict it to that custom setting only.

    scope: "private" or "public". Defaults to private when a context is
    given, public otherwise. A private entry must have a context.
    """
    scope = scope or ("private" if context else "public")
    if scope not in SCOPES:
        raise ValueError(f"scope must be one of {sorted(SCOPES)}")
    if scope == "private" and not context:
        raise ValueError("a private glossary entry needs a context (e.g. 'wmd')")
    with _lock:
        entries = _load_file(SCOPES[scope])
        entry = {
            "id": str(uuid.uuid4()),
            "term": term,
            "forced_translation": forced_translation,
            "source_lang": source_lang,
            "target_lang": target_lang,
            "context": context,
        }
        entries.append(entry)
        _save(entries, scope)
        return {**entry, "scope": scope}


def update_term(
    entry_id: str,
    term: str,
    forced_translation: ForcedTranslation,
    source_lang: str,
    target_lang: Optional[str] = None,
    context: Optional[str] = None,
    scope: Optional[str] = None,
) -> Optional[dict]:
    """Replace an entry's fields, keeping its id. Moves it between the
    private and public files when the scope changes. None if not found."""
    scope = scope or ("private" if context else "public")
    if scope not in SCOPES:
        raise ValueError(f"scope must be one of {sorted(SCOPES)}")
    if scope == "private" and not context:
        raise ValueError("a private glossary entry needs a context (e.g. 'wmd')")
    with _lock:
        for current_scope, path in SCOPES.items():
            entries = _load_file(path)
            if not any(e["id"] == entry_id for e in entries):
                continue
            entry = {
                "id": entry_id,
                "term": term,
                "forced_translation": forced_translation,
                "source_lang": source_lang,
                "target_lang": target_lang,
                "context": context,
            }
            if current_scope == scope:
                _save([entry if e["id"] == entry_id else e for e in entries], scope)
            else:
                _save([e for e in entries if e["id"] != entry_id], current_scope)
                _save(_load_file(SCOPES[scope]) + [entry], scope)
            return {**entry, "scope": scope}
        return None


def remove_term(entry_id: str) -> bool:
    with _lock:
        for scope, path in SCOPES.items():
            entries = _load_file(path)
            remaining = [e for e in entries if e["id"] != entry_id]
            if len(remaining) != len(entries):
                _save(remaining, scope)
                return True
        return False


def list_terms(
    source_lang: Optional[str] = None,
    target_lang: Optional[str] = None,
    scope: Optional[str] = None,
) -> list[dict]:
    entries = _load(scope)
    if source_lang:
        entries = [e for e in entries if e["source_lang"] == source_lang]
    if target_lang:
        entries = [e for e in entries if e.get("target_lang") in (None, target_lang)]
    return entries


_CODE_RE = re.compile(r"^[A-Z0-9][A-Z0-9&.\-]{1,9}$")


def _is_code(text: str) -> bool:
    """Acronyms and codes ("CGM", "NUS") read the same in every language."""
    return bool(_CODE_RE.match(text or ""))


def _surfaces(entry: dict) -> tuple[dict[str, str], Optional[str], bool]:
    """Every language this entry has wording for, plus its fallback text.

    The term itself is the wording in its source language. A plain-string
    forced translation is English (that's how every such entry was
    written), except a code like "CGM", which applies to every language.
    A dict's "default" is only a fallback reference. Third value: whether
    the fallback is forced for every target language (codes, and plain
    strings on entries written FROM English, which can't be English too).
    """
    forced = entry["forced_translation"]
    explicit: dict[str, str] = {}
    fallback: Optional[str] = None
    applies_everywhere = False
    if isinstance(forced, str):
        fallback = forced
        if entry["source_lang"] == "en":
            applies_everywhere = True
        else:
            explicit["en"] = forced
    else:
        for lang, text in forced.items():
            if lang == "default":
                fallback = text
            elif text:
                explicit[lang] = text
    explicit[entry["source_lang"]] = entry["term"]
    return explicit, fallback, applies_everywhere or _is_code(fallback)


def _collect(source_text: str, source_lang: str, target_lang: str, context: str) -> tuple[list[dict], list[dict]]:
    """(forced, hints) for one request.

    forced: the entry was written for this direction (its source language
    is the text's language) and has wording for the target language. These
    are mandatory, and the only ones used for whole-input answers, DeepL
    term protection and the "glossary applied" flags.

    hints: everything else the entry knows about, given to the AI as
    established wording rather than forced --
      * same direction, but no wording for this target language (Korean ->
        Japanese): the English is shown as a reference;
      * any other direction (English -> Korean, English <-> Chinese): the
        wording in the two languages, as a strong suggestion. Not forced,
        because a word like "elder" is common outside its church sense.
    """
    normalized_context = (context or "").strip().lower()
    candidates = []

    for entry in _load():
        entry_context = entry.get("context")
        if entry_context is not None and entry_context.strip().lower() != normalized_context:
            continue
        explicit, fallback, fallback_forced = _surfaces(entry)
        source_surface = explicit.get(source_lang)
        if not source_surface or not _term_spans(source_surface, source_text):
            continue

        if entry["source_lang"] == source_lang:
            entry_target = entry.get("target_lang")
            if entry_target is not None and entry_target != target_lang:
                continue
            target_surface = explicit.get(target_lang) or (fallback if fallback_forced else None)
            if target_surface:
                candidates.append({**entry, "forced_translation": target_surface, "kind": "forced"})
            else:
                reference = explicit.get("en") or fallback
                if reference:
                    candidates.append({**entry, "forced_translation": None, "reference": reference,
                                       "kind": "hint"})
        else:
            target_surface = explicit.get(target_lang)
            if target_surface and target_surface != source_surface:
                candidates.append({**entry, "term": source_surface, "original_term": entry["term"],
                                   "forced_translation": target_surface, "kind": "hint"})

    kept = _drop_shadowed(candidates, source_text)
    forced = [m for m in kept if m["kind"] == "forced"]
    hints = [m for m in kept if m["kind"] == "hint"]
    return forced, hints


def find_matches(source_text: str, source_lang: str, target_lang: str, context: str) -> list[dict]:
    """Glossary rules that MUST apply to this request (see _collect), each
    with "forced_translation" resolved to plain text for the target
    language. Entries scoped to another setting never apply."""
    return _collect(source_text, source_lang, target_lang, context)[0]


def find_hints(source_text: str, source_lang: str, target_lang: str, context: str) -> list[dict]:
    """Established wording the AI should follow but isn't forced to (see
    _collect). "forced_translation" is the suggested wording, or None with
    a "reference" (English) when the target language has none yet."""
    return _collect(source_text, source_lang, target_lang, context)[1]


_EDGE_PUNCTUATION = " \t\r\n.,!?;:'\"()[]{}。、！？「」『』…~-"


def exact_match(text: str, source_lang: str, target_lang: str, context: str) -> Optional[str]:
    """When the WHOLE input is one glossary term (ignoring surrounding
    whitespace/punctuation, e.g. "선생님" or "섭리?"), returns its forced
    translation -- the answer is already known, so no AI call is needed.
    Returns None otherwise. Same source/target/context rules as
    find_matches(); ASCII terms compare case-insensitively.
    """
    core = (text or "").strip(_EDGE_PUNCTUATION)
    if not core:
        return None
    for m in find_matches(core, source_lang, target_lang, context):
        term = m["term"]
        if core == term or (term.isascii() and core.lower() == term.lower()):
            return m["forced_translation"]
    return None


def _term_spans(term: str, text: str) -> list[tuple[int, int]]:
    """(start, end) of every occurrence of term in text. Terms written in
    plain ASCII letters/digits ("CGM") must match as a whole word, so a
    short English term doesn't fire inside a longer word ("cat" in
    "category"). Other scripts (Korean, CJK) have no reliable word
    boundaries -- particles attach directly -- so they match anywhere.
    """
    if not term:
        return []
    if term.isascii() and term.replace(" ", "").isalnum():
        pattern = r"(?<![A-Za-z0-9])" + re.escape(term) + r"(?![A-Za-z0-9])"
        return [(m.start(), m.end()) for m in re.finditer(pattern, text, re.IGNORECASE)]
    return [(m.start(), m.end()) for m in re.finditer(re.escape(term), text)]


def _drop_shadowed(matches: list[dict], text: str) -> list[dict]:
    """Longest match wins. "선생" is inside "선생님", "예배" inside
    "주일예배": without this, text containing only "선생님" matched BOTH
    entries and the prompt got two contradictory rules ("must be The
    Teacher" AND "must be Seonsang"). A shorter term is kept only if it
    also occurs somewhere NOT covered by a longer matched term.
    """
    # Same length (e.g. the SAME term in both glossaries): the more specific
    # entry claims the text first -- private, then a public entry scoped to
    # this context, then a general public one -- so only it survives.
    def specificity(m: dict) -> int:
        if m.get("scope") == "private":
            return 2
        return 1 if m.get("context") else 0

    longest_first = sorted(matches, key=lambda m: (len(m["term"]), specificity(m)), reverse=True)
    covered: list[tuple[int, int]] = []
    kept = []
    for m in longest_first:
        spans = _term_spans(m["term"], text)
        free = [s for s in spans if not any(c[0] <= s[0] and s[1] <= c[1] for c in covered)]
        if free:
            kept.append(m)
            covered.extend(free)
    return kept


def build_glossary_instruction(matches: list[dict], hints: Optional[list[dict]] = None,
                               target_name: str = "the target language") -> str:
    """Prompt block for the forced rules (mandatory) and the hints
    (established wording). Empty string when there are neither, so callers
    can always concatenate it."""
    out = ""
    if matches:
        lines = [
            f'- "{m["term"]}" MUST be translated as "{m["forced_translation"]}", exactly, every time it appears. '
            "Build correct, natural grammar around this fixed translation rather than changing it to fit the sentence."
            for m in matches
        ]
        out += (
            "MANDATORY TERMINOLOGY (these overrides are non-negotiable and take priority over "
            "any other translation choice):\n" + "\n".join(lines) + "\n\n"
        )
    if hints:
        lines = []
        for h in hints:
            if h.get("forced_translation"):
                lines.append(f'- "{h["term"]}" -> "{h["forced_translation"]}"')
            else:
                lines.append(
                    f'- "{h["term"]}" has no fixed {target_name} wording yet. Its established English rendering '
                    f'is "{h["reference"]}": translate it to carry that meaning, and keep it consistent.'
                )
        out += (
            "ESTABLISHED TERMINOLOGY OF THIS SETTING (use this wording wherever the text uses the word "
            "in this sense; only deviate when the text clearly means something else):\n" + "\n".join(lines) + "\n\n"
        )
    return out
