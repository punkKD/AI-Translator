"""Per-visitor limits on the calls that cost money.

Every translation, photo, check or word lookup is a paid API call
(Cohere / DeepL / Google), and the app has no accounts: anyone who can
reach the URL can use it. These limits stop one visitor -- or a script --
from running up the bill, and a daily total caps the worst case.

Counted: POST requests under /translate/ (except the glossary and
History, which cost nothing) and live-speech connections. Not counted:
everything else (pages, History, health checks).

Limits come from .env; 0 switches one off:

    RATE_LIMIT_PER_MINUTE=40     per visitor, any 60 seconds
    RATE_LIMIT_PER_DAY=1500      per visitor, per day (server time)
    RATE_LIMIT_TOTAL_PER_DAY=8000  all visitors together, per day
    RATE_LIMIT_SOCKETS=3         live-speech connections open at once, per visitor

A visitor is an account when logged in, otherwise an IP address. The
app only listens on 127.0.0.1 behind Caddy / Tailscale, so the real
address is the one the proxy appended last to X-Forwarded-For (a client
can put anything at the front of that header, but not after its own
proxy's entry).

Counts are kept in memory: a restart resets them.
"""

import json
import os
import time
from collections import defaultdict, deque
from datetime import date
from ipaddress import ip_address


def _env_int(name: str, default: int) -> int:
    try:
        return max(0, int(os.getenv(name, default)))
    except ValueError:
        return default


FREE_PREFIXES = ("/translate/glossary", "/translate/history")


class Limits:
    def __init__(self, per_minute=None, per_day=None, total_per_day=None, sockets=None, clock=time.monotonic, today=date.today):
        self.per_minute = _env_int("RATE_LIMIT_PER_MINUTE", 40) if per_minute is None else per_minute
        self.per_day = _env_int("RATE_LIMIT_PER_DAY", 1500) if per_day is None else per_day
        self.total_per_day = _env_int("RATE_LIMIT_TOTAL_PER_DAY", 8000) if total_per_day is None else total_per_day
        self.sockets = _env_int("RATE_LIMIT_SOCKETS", 3) if sockets is None else sockets
        self.clock, self.today = clock, today
        self.recent: dict[str, deque] = defaultdict(deque)  # visitor -> call times, last 60 s
        self.day = today()
        self.daily: dict[str, int] = defaultdict(int)
        self.total = 0
        self.open_sockets: dict[str, int] = defaultdict(int)

    def _roll_day(self):
        if self.today() != self.day:
            self.day, self.daily, self.total = self.today(), defaultdict(int), 0

    def check(self, visitor: str):
        """Count one call. Returns None if allowed, else (message, retry_after_seconds)."""
        self._roll_day()
        now = self.clock()
        window = self.recent[visitor]
        while window and now - window[0] >= 60:
            window.popleft()
        if self.total_per_day and self.total >= self.total_per_day:
            return "The app has reached its limit for today. Please try again tomorrow.", 3600
        if self.per_day and self.daily[visitor] >= self.per_day:
            return "You've reached today's limit. Please try again tomorrow.", 3600
        if self.per_minute and len(window) >= self.per_minute:
            wait = max(1, int(60 - (now - window[0])) + 1)
            return f"Too many requests. Please wait {wait} seconds.", wait
        window.append(now)
        self.daily[visitor] += 1
        self.total += 1
        if len(self.recent) > 5000:  # forget idle visitors
            for key in [k for k, v in self.recent.items() if not v or now - v[-1] >= 60]:
                del self.recent[key]
        return None

    def socket_opened(self, visitor: str):
        if self.sockets and self.open_sockets[visitor] >= self.sockets:
            return "Too many live sessions open. Close one and try again.", 5
        blocked = self.check(visitor)
        if blocked:
            return blocked
        self.open_sockets[visitor] += 1
        return None

    def socket_closed(self, visitor: str):
        self.open_sockets[visitor] = max(0, self.open_sockets[visitor] - 1)
        if not self.open_sockets[visitor]:
            del self.open_sockets[visitor]


def visitor_of(scope) -> str:
    peer = (scope.get("client") or ("", 0))[0] or "unknown"
    forwarded = ""
    for name, value in scope.get("headers") or []:
        if name == b"x-forwarded-for":
            forwarded = value.decode("latin-1")
    try:
        behind_proxy = ip_address(peer).is_private or ip_address(peer).is_loopback
    except ValueError:
        behind_proxy = False
    if behind_proxy and forwarded:
        last = forwarded.split(",")[-1].strip()
        if last:
            return last
    return peer


def account_of(scope) -> str | None:
    """Logged-in people are counted per account, wherever they connect from."""
    from functions import accounts

    try:
        user = accounts.user_for_token(accounts.cookie_token(scope))
    except Exception:
        return None
    return f"user:{user['id']}" if user else None


def counted(scope) -> bool:
    path = scope.get("path", "")
    if not path.startswith("/translate/") or path.startswith(FREE_PREFIXES):
        return False
    if scope["type"] == "websocket":
        return True
    return scope["type"] == "http" and scope.get("method") == "POST"


class RateLimitMiddleware:
    def __init__(self, app, limits: Limits | None = None):
        self.app = app
        self.limits = limits or Limits()

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket") or not counted(scope):
            return await self.app(scope, receive, send)
        visitor = account_of(scope) or visitor_of(scope)

        if scope["type"] == "http":
            blocked = self.limits.check(visitor)
            if not blocked:
                return await self.app(scope, receive, send)
            message, retry = blocked
            body = json.dumps({"detail": message}).encode()
            await send({"type": "http.response.start", "status": 429, "headers": [
                (b"content-type", b"application/json"),
                (b"retry-after", str(retry).encode()),
                (b"content-length", str(len(body)).encode()),
            ]})
            await send({"type": "http.response.body", "body": body})
            return

        blocked = self.limits.socket_opened(visitor)
        if blocked:
            # Accept just long enough to say why, in the socket's own
            # error format, so the app can show it.
            await receive()  # websocket.connect
            await send({"type": "websocket.accept"})
            await send({"type": "websocket.send", "text": json.dumps({"type": "error", "message": blocked[0]})})
            await send({"type": "websocket.close", "code": 1008})
            return
        try:
            await self.app(scope, receive, send)
        finally:
            self.limits.socket_closed(visitor)
