"""Account endpoints: log in and out, sign up with an invite, the first
admin, saved words/phrases that follow the account, and people management
for admins. See functions/accounts.py for the rules.

The login token travels in an HttpOnly cookie, so the page's JavaScript
never sees it and every request (live-speech sockets and <audio> loads
included) carries it automatically. Requests from other websites are
refused before they get here (functions/originCheck.py).
"""

import os
from typing import Optional

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel

from functions import accounts, retention
from functions.accounts import AccountError

router = APIRouter(prefix="/translate/auth")


# ------------------------------------------------------------- helpers ----

def token_of(request: Request) -> Optional[str]:
    return request.cookies.get(accounts.COOKIE)


def current_user(request: Request) -> Optional[dict]:
    return accounts.user_for_token(token_of(request))


def request_owner(request: Request, device_id: Optional[str]) -> Optional[str]:
    """Whose history this request reads or writes (accounts.owner_for)."""
    return accounts.owner_for(token_of(request), device_id)


def require_user(request: Request, roles: tuple = accounts.ROLES) -> dict:
    user = current_user(request)
    if user is None:
        raise HTTPException(status_code=401, detail="Log in first.")
    if user["role"] not in roles:
        raise HTTPException(status_code=403, detail="Your account can't do that.")
    return user


def _fail(err: AccountError):
    raise HTTPException(status_code=err.status, detail=str(err))


def _is_https(request: Request) -> bool:
    proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip()
    return (proto or request.url.scheme) == "https"


def _log_in_response(request: Request, response: Response, user: dict, device_id: Optional[str]) -> dict:
    token = accounts.start_session(user["id"])
    response.set_cookie(
        accounts.COOKIE,
        token,
        max_age=accounts.SESSION_DAYS * 24 * 60 * 60,
        httponly=True,
        samesite="lax",
        secure=_is_https(request),
        path="/",
    )
    # History made on this phone before logging in becomes the account's.
    moved = 0
    device_id = (device_id or "").strip()
    if device_id and not device_id.startswith("u:"):
        moved = retention.move_device_data(device_id, accounts.owner_key(user))
    return {"user": user, "moved": moved}


# ----------------------------------------------------------- logging in ----

@router.get("/me")
def me(request: Request):
    return {"user": current_user(request), "setup_needed": accounts.setup_needed()}


class SetupIn(BaseModel):
    pin: str
    username: str
    password: str
    device_id: Optional[str] = None


@router.post("/setup")
def setup(body: SetupIn, request: Request, response: Response):
    """The first admin account, made with ADMIN_PIN while no accounts exist."""
    try:
        user = accounts.create_first_admin(body.pin, os.getenv("ADMIN_PIN", "").strip(), body.username, body.password)
    except AccountError as e:
        _fail(e)
    return _log_in_response(request, response, user, body.device_id)


class SignUpIn(BaseModel):
    code: str
    username: str
    password: str
    device_id: Optional[str] = None


@router.post("/signup")
def sign_up(body: SignUpIn, request: Request, response: Response):
    try:
        user = accounts.sign_up(body.code, body.username, body.password)
    except AccountError as e:
        _fail(e)
    return _log_in_response(request, response, user, body.device_id)


class LoginIn(BaseModel):
    username: str
    password: str
    device_id: Optional[str] = None


@router.post("/login")
def log_in(body: LoginIn, request: Request, response: Response):
    try:
        user = accounts.log_in(body.username, body.password)
    except AccountError as e:
        _fail(e)
    return _log_in_response(request, response, user, body.device_id)


@router.post("/logout")
def log_out(request: Request, response: Response):
    accounts.end_session(token_of(request))
    response.delete_cookie(accounts.COOKIE, path="/")
    return {"ok": True}


class PasswordIn(BaseModel):
    current: str
    new: str


@router.post("/password")
def change_password(body: PasswordIn, request: Request):
    user = require_user(request)
    try:
        accounts.change_password(user["id"], body.current, body.new, keep_token=token_of(request))
    except AccountError as e:
        _fail(e)
    return {"ok": True}


class DeleteAccountIn(BaseModel):
    password: str


@router.post("/delete-account")
def delete_account(body: DeleteAccountIn, request: Request, response: Response):
    """Deletes the account and everything stored for it."""
    user = require_user(request)
    try:
        accounts.log_in(user["username"], body.password)  # confirm it's really them
        accounts.delete_user(user["id"])
    except AccountError as e:
        _fail(e)
    removed = retention.delete_device_data(accounts.owner_key(user))
    response.delete_cookie(accounts.COOKIE, path="/")
    return {"deleted": True, **removed}


# ------------------------------------------- saved words and phrases ----

@router.get("/data/{kind}")
def get_saved(kind: str, request: Request):
    user = require_user(request)
    if kind not in accounts.SYNC_KINDS:
        raise HTTPException(status_code=404, detail="Unknown list.")
    items = accounts.get_user_data(user["id"], kind)
    return {"items": items if items is not None else [], "stored": items is not None}


class SavedIn(BaseModel):
    items: list


@router.put("/data/{kind}")
def put_saved(kind: str, body: SavedIn, request: Request):
    user = require_user(request)
    try:
        accounts.put_user_data(user["id"], kind, body.items)
    except AccountError as e:
        _fail(e)
    return {"ok": True}


# ---------------------------------------------------------------- admin ----

@router.get("/users")
def list_users(request: Request):
    require_user(request, ("admin",))
    return {"users": accounts.list_users()}


class UserUpdateIn(BaseModel):
    role: Optional[str] = None
    disabled: Optional[bool] = None


@router.patch("/users/{user_id}")
def update_user(user_id: int, body: UserUpdateIn, request: Request):
    require_user(request, ("admin",))
    try:
        return accounts.update_user(user_id, role=body.role, disabled=body.disabled)
    except AccountError as e:
        _fail(e)


@router.post("/users/{user_id}/reset-password")
def reset_password(user_id: int, request: Request):
    require_user(request, ("admin",))
    try:
        return {"password": accounts.reset_password(user_id)}
    except AccountError as e:
        _fail(e)


class InviteIn(BaseModel):
    role: str = "user"
    label: str = ""


@router.post("/invites")
def create_invite(body: InviteIn, request: Request):
    admin = require_user(request, ("admin",))
    try:
        return accounts.create_invite(admin["id"], body.role, body.label)
    except AccountError as e:
        _fail(e)


@router.get("/invites")
def list_invites(request: Request):
    require_user(request, ("admin",))
    return {"invites": accounts.list_invites()}


@router.delete("/invites/{invite_id}")
def revoke_invite(invite_id: str, request: Request):
    require_user(request, ("admin",))
    if not accounts.revoke_invite(invite_id):
        raise HTTPException(status_code=404, detail="Invite not found.")
    return {"ok": True}
