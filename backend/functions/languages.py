"""Language code <-> name mapping.

Kept in sync with frontend/src/constants/languages.js. The frontend sends
ISO codes ("ko"), but the Cohere prompts read better with full names
("Korean"), so we translate between them here.
"""

LANGUAGE_NAMES = {
    "auto": "the source language",
    "en": "English",
    "fr": "French",
    "es": "Spanish",
    "it": "Italian",
    "de": "German",
    "pt": "Portuguese",
    "ja": "Japanese",
    "ko": "Korean",
    "zh": "Chinese",
    "zh-cn": "Chinese",
    "zh-tw": "Chinese",
    "ar": "Arabic",
    "ru": "Russian",
    "pl": "Polish",
    "tr": "Turkish",
    "vi": "Vietnamese",
    "nl": "Dutch",
    "cs": "Czech",
    "id": "Indonesian",
    "uk": "Ukrainian",
    "ro": "Romanian",
    "el": "Greek",
    "hi": "Hindi",
    "he": "Hebrew",
    "fa": "Persian",
}

# Reverse lookup so a model that replies "Korean" still resolves to "ko".
NAME_TO_CODE = {name.lower(): code for code, name in LANGUAGE_NAMES.items() if code != "auto"}


def name_for(code: str) -> str:
    """'ko' -> 'Korean'. Unknown codes are returned unchanged."""
    return LANGUAGE_NAMES.get((code or "").lower(), code)


def code_for(name: str) -> str:
    """'Korean' -> 'ko'. Unknown names are returned unchanged."""
    return NAME_TO_CODE.get((name or "").strip().lower(), name)


def normalise_code(code: str) -> str:
    """Collapse regional variants langdetect returns, e.g. zh-cn -> zh."""
    code = (code or "").lower()
    if code.startswith("zh"):
        return "zh"
    return code.split("-")[0] if "-" in code else code
