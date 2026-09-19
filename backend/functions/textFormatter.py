import re


def parse_translation_response(raw_text: str):
    """Split a Cohere reply into (translation, notes).

    Expects the shape the prompt asks for:
        **Translation:**
        ...
        **Translator's Notes:**
        ...

    Returns a tuple, so callers unpack as:
        translated_text, translator_notes = parse_translation_response(raw)

    Hardened against two things the model does in practice:
      1. Omitting the headers and just returning the translation. The old
         version returned ("", "") here, so the UI showed a blank card.
      2. Drifting on header wording ("Translation Notes" instead of
         "Translator's Notes"), which silently dropped the notes.
    """
    if not raw_text or not raw_text.strip():
        return "", ""

    parts = re.split(r"\*\*(.+?):\*\*", raw_text.strip())

    sections = {}
    for i in range(1, len(parts) - 1, 2):
        header = parts[i].strip().lower()
        content = parts[i + 1].strip()
        sections[header] = content

    translation = ""
    notes = ""

    # Match on substrings so header wording can drift without losing content.
    # Check "note" first: "translation notes" contains both keywords, and
    # notes is the more specific match.
    for header, content in sections.items():
        if "note" in header:
            notes = content
        elif "translation" in header or "translated" in header:
            translation = content

    # No recognisable headers at all - treat the whole reply as the
    # translation rather than returning nothing.
    if not translation:
        translation = raw_text.strip()

    # Safety net: even with an explicit prompt instruction requiring a
    # bold "**Translator's Notes:**" heading, a model can still append
    # notes as plain, unheaded text directly after the translation --
    # confirmed as a real, reproducible failure mode, not just a
    # theoretical one. The regex split above only recognizes bold-wrapped
    # headers, so plain text like "Translator's Notes: ..." tacked onto
    # the end would otherwise silently stay glued to the translation. Only
    # runs when a notes section wasn't ALREADY found via a real header,
    # so it never overwrites a properly-parsed one.
    if not notes:
        leaked = re.split(
            r"\n+\s*Translator'?s?\s+Notes?\s*:\s*",
            translation,
            maxsplit=1,
            flags=re.IGNORECASE,
        )
        if len(leaked) == 2:
            translation, notes = leaked[0].strip(), leaked[1].strip()

    return translation, notes
