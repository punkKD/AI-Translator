"""Only this app's own pages may use the API.

The app's pages and its API share one address, so a browser never needs
permission to call the API from anywhere else. Without this check, any
website a person visits could quietly make their browser call this API:
open live-speech sessions, run translations on the operator's API keys, or
wipe that person's history.

Browsers always say which site a request came from (the Origin header) on
anything that isn't a plain page load. Requests whose Origin is a
different site are refused. Requests without an Origin (curl, scripts,
the app's own page loads) pass: they aren't coming from another site in
someone's browser, and the rate limits still apply to them.

ALLOWED_ORIGINS (comma-separated, e.g. "https://app.example.com") adds
other sites that may call the API, for a frontend hosted elsewhere.
"""

import os
from urllib.parse import urlsplit

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def allowed_origins() -> set[str]:
    raw = os.getenv("ALLOWED_ORIGINS", "")
    return {o.strip().rstrip("/").lower() for o in raw.split(",") if o.strip()}


def _headers(scope) -> dict[str, str]:
    return {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}


def origin_allowed(scope, allowed: set[str] | None = None) -> bool:
    headers = _headers(scope)
    origin = headers.get("origin", "").strip().rstrip("/").lower()
    if not origin:
        return True
    if origin in (allowed if allowed is not None else allowed_origins()):
        return True
    origin_host = urlsplit(origin).netloc
    if not origin_host or origin == "null":
        return False
    # Same site: the page's address matches the one this request was sent
    # to. Behind Caddy / Tailscale that can be the forwarded host; a page on
    # another site can't set that header (it isn't one browsers let a page
    # add without the API's permission).
    hosts = {headers.get("host", "").lower()}
    hosts.update(h.strip().lower() for h in headers.get("x-forwarded-host", "").split(",") if h.strip())
    return origin_host in hosts


class OriginCheckMiddleware:
    def __init__(self, app, allowed: set[str] | None = None):
        self.app = app
        self.allowed = allowed if allowed is not None else allowed_origins()

    async def __call__(self, scope, receive, send):
        kind = scope["type"]
        checked = kind == "websocket" or (kind == "http" and scope.get("method", "GET") not in SAFE_METHODS)
        if not checked or origin_allowed(scope, self.allowed):
            await self.app(scope, receive, send)
            return

        if kind == "websocket":
            await receive()  # the "websocket.connect" event; closing now refuses it
            await send({"type": "websocket.close", "code": 1008})
            return
        body = b'{"detail":"Requests from other websites are not allowed."}'
        await send({
            "type": "http.response.start",
            "status": 403,
            "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())],
        })
        await send({"type": "http.response.body", "body": body})
