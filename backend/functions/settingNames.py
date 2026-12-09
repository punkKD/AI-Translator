"""Other names for a custom setting.

A custom setting such as "myorg" can also be typed by its local names --
in Korean, Chinese, romanised -- and the app treats them as the same
setting: same glossary, same examples, same translation memory, same
History label.

The names are NOT in the code (this repo is public, and the names would
say what a private setting is about). They come from the server's .env:

    SETTING_NAMES=myorg: name1, name2, name3; other: name4

Matching ignores case, spaces and hyphens, so "Seoul-Station",
"seoul station" and "SEOULSTATION" are one name. The setting's own
name always matches itself. Anything unknown passes through unchanged.
"""

import os
import re
from typing import Annotated, Optional

from pydantic import AfterValidator


def _key(name: str) -> str:
    return re.sub(r"[\s\-_·・.]+", "", name or "").casefold()


def parse_names(spec: str) -> dict[str, str]:
    """'myorg: a, b; x: c' -> {key(a): 'myorg', key(b): 'myorg', key(myorg): 'myorg', ...}"""
    names: dict[str, str] = {}
    for group in (spec or "").split(";"):
        if ":" not in group:
            continue
        setting, others = group.split(":", 1)
        setting = setting.strip()
        if not setting:
            continue
        names[_key(setting)] = setting
        for other in others.split(","):
            if _key(other):
                names[_key(other)] = setting
    return names


_NAMES = parse_names(os.getenv("SETTING_NAMES", ""))


def canonical_setting(context: Optional[str], names: Optional[dict[str, str]] = None) -> Optional[str]:
    """The setting a typed name stands for; unknown names come back as typed
    (trimmed). None stays None."""
    if context is None:
        return None
    typed = context.strip()
    table = _NAMES if names is None else names
    return table.get(_key(typed), typed) if typed else typed


def is_setting_name(name: Optional[str]) -> bool:
    """True when the name is a configured setting or one of its names."""
    return bool(_key(name or "")) and _key(name) in _NAMES


# Use as the type of a request's `context` field: the name is resolved as
# the request arrives, so everything downstream sees the setting's one name.
SettingName = Annotated[str, AfterValidator(canonical_setting)]
OptionalSettingName = Annotated[Optional[str], AfterValidator(canonical_setting)]
