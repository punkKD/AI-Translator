"""Glossary editing from the app, for editor and admin accounts.

The private glossary holds organisation-specific terms, and the app is
reachable by anyone on the home network or the Tailscale network -- so every
endpoint here needs a logged-in editor or admin (functions/accounts.py).

Before the first account exists, the PIN set as ADMIN_PIN in .env (sent in
the X-Admin-Pin header) still opens it, so nothing changes until accounts
are set up. Once there are accounts the PIN no longer opens the glossary.

Brute-force guard: after MAX_FAILURES wrong PINs in a row, every attempt
is refused for LOCKOUT_SECONDS. Deliberately global rather than per
client: behind Caddy / Tailscale every request comes from the proxy's
address, so per-client counting wouldn't actually separate anyone.

Changes take effect on the next translation: the glossary files are read
fresh on every lookup, no restart needed.
"""

import hmac
import os
import threading
import time
from typing import Optional

from fastapi import APIRouter, Header, HTTPException, Request
from pydantic import BaseModel, field_validator

from functions import accounts, glossary
from functions.settingNames import canonical_setting

router = APIRouter(prefix="/translate/glossary")

ADMIN_PIN = os.getenv("ADMIN_PIN", "").strip()
MAX_FAILURES = 5
LOCKOUT_SECONDS = 600

_guard = threading.Lock()
_failures = 0
_locked_until = 0.0


def _require_editor(request: Request, pin: Optional[str]) -> None:
    user = accounts.user_for_token(request.cookies.get(accounts.COOKIE))
    if user and user["role"] in accounts.GLOSSARY_ROLES:
        return
    if not accounts.setup_needed():
        if user:
            raise HTTPException(status_code=403, detail="Only editor and admin accounts can open the glossary.")
        raise HTTPException(status_code=401, detail="Log in with an editor or admin account to open the glossary.")
    _require_pin(pin)


def _require_pin(pin: Optional[str]) -> None:
    global _failures, _locked_until
    if not ADMIN_PIN:
        raise HTTPException(status_code=503, detail="Glossary editing is off: set ADMIN_PIN in the server's .env.")
    with _guard:
        now = time.time()
        if now < _locked_until:
            minutes = int((_locked_until - now) // 60) + 1
            raise HTTPException(status_code=429, detail=f"Too many wrong PINs. Try again in {minutes} min.")
        if pin and hmac.compare_digest(pin.encode(), ADMIN_PIN.encode()):
            _failures = 0
            return
        _failures += 1
        if _failures >= MAX_FAILURES:
            _failures = 0
            _locked_until = now + LOCKOUT_SECONDS
        raise HTTPException(status_code=401, detail="Wrong PIN.")


class GlossaryEntryIn(BaseModel):
    term: str
    # Text for each target language, e.g. {"en": "Wolmyeongdong", "zh": "月明洞"}.
    # "default" (optional) applies to any other target language.
    translations: dict[str, str]
    source_lang: str = "ko"
    context: Optional[str] = None
    scope: str = "private"

    @field_validator("term")
    @classmethod
    def _term(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("term is empty")
        return v

    @field_validator("translations")
    @classmethod
    def _translations(cls, v: dict[str, str]) -> dict[str, str]:
        clean = {k.strip().lower(): t.strip() for k, t in v.items() if k.strip() and t and t.strip()}
        if not clean:
            raise ValueError("at least one translation is needed")
        return clean

    def forced_translation(self):
        """English only -> a plain string (the format every English-only
        entry uses); otherwise one entry per language. Languages without
        wording get the English as a reference, not forced (glossary._collect)."""
        forced = dict(self.translations)
        if set(forced) == {"en"}:
            return forced["en"]
        return forced

    def clean_context(self) -> Optional[str]:
        return canonical_setting(self.context or "") or None


def _bad_request(e: ValueError):
    raise HTTPException(status_code=400, detail=str(e))


@router.post("/unlock")
def unlock(request: Request, x_admin_pin: Optional[str] = Header(default=None)) -> dict:
    """Lets the app check a PIN before showing the glossary."""
    _require_editor(request, x_admin_pin)
    return {"ok": True}


@router.get("")
def list_entries(request: Request, scope: Optional[str] = None, x_admin_pin: Optional[str] = Header(default=None)) -> dict:
    _require_editor(request, x_admin_pin)
    if scope and scope not in glossary.SCOPES:
        raise HTTPException(status_code=400, detail="scope must be private or public")
    entries = glossary.list_terms(scope=scope)
    entries.sort(key=lambda e: e["term"])
    return {"entries": entries}


@router.post("")
def add_entry(body: GlossaryEntryIn, request: Request, x_admin_pin: Optional[str] = Header(default=None)) -> dict:
    _require_editor(request, x_admin_pin)
    try:
        return glossary.add_term(body.term, body.forced_translation(), body.source_lang,
                                 None, body.clean_context(), body.scope)
    except ValueError as e:
        _bad_request(e)


@router.put("/{entry_id}")
def update_entry(entry_id: str, body: GlossaryEntryIn, request: Request, x_admin_pin: Optional[str] = Header(default=None)) -> dict:
    _require_editor(request, x_admin_pin)
    try:
        entry = glossary.update_term(entry_id, body.term, body.forced_translation(), body.source_lang,
                                     None, body.clean_context(), body.scope)
    except ValueError as e:
        _bad_request(e)
    if entry is None:
        raise HTTPException(status_code=404, detail="Entry not found")
    return entry


@router.delete("/{entry_id}")
def delete_entry(entry_id: str, request: Request, x_admin_pin: Optional[str] = Header(default=None)) -> dict:
    _require_editor(request, x_admin_pin)
    if not glossary.remove_term(entry_id):
        raise HTTPException(status_code=404, detail="Entry not found")
    return {"deleted": entry_id}
