"""HTTP security: headers, HTTPS, body limits, rate limiting, CSRF and password auth."""

from __future__ import annotations

import hmac
import secrets
import threading
import time
from collections import deque

from fastapi import HTTPException, Request
from starlette.datastructures import URL
from starlette.responses import RedirectResponse, Response
from starlette.types import ASGIApp, Receive, Scope, Send

from app.settings import Settings

CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; "
    "frame-ancestors 'none'; form-action 'self'"
)

BASE_HEADERS = {
    "Content-Security-Policy": CSP,
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Cache-Control": "no-store, max-age=0",
    "Pragma": "no-cache",
}

HEALTH_PATH = "/healthz"


def client_ip(request: Request, trust_proxy: bool) -> str:
    """Client IP for rate limiting.

    Behind one trusted proxy the *rightmost* X-Forwarded-For entry is the address the
    proxy itself saw; entries to its left are client-controlled and can be spoofed.
    """
    if trust_proxy:
        fwd = request.headers.get("x-forwarded-for")
        if fwd:
            return fwd.split(",")[-1].strip()
    return request.client.host if request.client else "unknown"


def request_scheme(request: Request, trust_proxy: bool) -> str:
    if trust_proxy:
        proto = request.headers.get("x-forwarded-proto")
        if proto:
            return proto.split(",")[-1].strip().lower()
    return request.url.scheme


class SecurityMiddleware:
    """Pure ASGI middleware: HTTPS redirect, body size cap, security headers."""

    def __init__(self, app: ASGIApp, settings: Settings) -> None:
        self.app = app
        self.settings = settings

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request = Request(scope)
        s = self.settings

        if (
            s.force_https
            and scope["path"] != HEALTH_PATH
            and request_scheme(request, s.trust_proxy) != "https"
        ):
            # Yalnızca Host başlığı kullanılır; X-Forwarded-Host istemci tarafından
            # değiştirilebildiği için açık yönlendirmeye (open redirect) yol açabilir.
            url = URL(scope=scope).replace(scheme="https")
            await RedirectResponse(str(url), status_code=308)(scope, receive, send)
            return

        length = request.headers.get("content-length")
        if length is not None:
            try:
                too_big = int(length) > s.max_body_bytes
            except ValueError:
                too_big = True
            if too_big:
                await _json_error(413, "İstek çok büyük.")(scope, receive, send)
                return

        async def send_with_headers(message) -> None:
            if message["type"] == "http.response.start":
                headers = [
                    (k, v) for k, v in message.get("headers", [])
                    if k.lower() not in {b"server", b"cache-control"}
                ]
                for k, v in BASE_HEADERS.items():
                    headers.append((k.lower().encode(), v.encode()))
                if s.force_https:
                    headers.append(
                        (b"strict-transport-security", b"max-age=63072000; includeSubDomains")
                    )
                message["headers"] = headers
            await send(message)

        await self.app(scope, receive, send_with_headers)


def _json_error(status: int, detail: str) -> Response:
    import json

    return Response(
        json.dumps({"detail": detail}, ensure_ascii=False),
        status_code=status,
        media_type="application/json",
    )


async def read_limited_body(request: Request, limit: int) -> bytes:
    """Read the body without trusting Content-Length (chunked uploads are capped too)."""
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > limit:
            raise HTTPException(status_code=413, detail="İstek çok büyük.")
        chunks.append(chunk)
    return b"".join(chunks)


class RateLimiter:
    """In-memory sliding-window limiter (per process; fine for a single small instance)."""

    def __init__(self) -> None:
        self._hits: dict[tuple[str, str], deque[float]] = {}
        self._lock = threading.Lock()
        self._last_sweep = time.monotonic()

    def check(self, bucket: str, key: str, limit: int, window: float = 60.0) -> None:
        now = time.monotonic()
        with self._lock:
            if now - self._last_sweep > 300:
                self._sweep(now, window)
            q = self._hits.setdefault((bucket, key), deque())
            while q and now - q[0] > window:
                q.popleft()
            if len(q) >= limit:
                raise HTTPException(
                    status_code=429,
                    detail="Çok fazla istek. Lütfen biraz sonra tekrar deneyin.",
                    headers={"Retry-After": str(int(window))},
                )
            q.append(now)

    def _sweep(self, now: float, window: float) -> None:
        for k in [k for k, q in self._hits.items() if not q or now - q[-1] > window]:
            del self._hits[k]
        self._last_sweep = now

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


CSRF_HEADER = "x-csrf-token"


def ensure_csrf_token(request: Request) -> str:
    token = request.session.get("csrf")
    if not token:
        token = secrets.token_urlsafe(32)
        request.session["csrf"] = token
    return token


def verify_csrf(request: Request, trust_proxy: bool = False) -> None:
    expected = request.session.get("csrf")
    sent = request.headers.get(CSRF_HEADER, "")
    if not expected or not hmac.compare_digest(expected, sent):
        raise HTTPException(status_code=403, detail="Geçersiz veya eksik CSRF anahtarı.")
    origin = request.headers.get("origin")
    if origin is not None and origin != "null":
        host = request.headers.get("host", "")
        if origin.split("://", 1)[-1] != host:
            raise HTTPException(status_code=403, detail="Geçersiz kaynak (origin).")


def is_authenticated(request: Request, settings: Settings) -> bool:
    """Logged in, and the login is younger than ``session_max_age`` (server-side check;
    the cookie itself is a browser-session cookie without an expiry date)."""
    if not settings.auth_required:
        return True
    at = request.session.get("auth_at")
    return isinstance(at, (int, float)) and 0 <= time.time() - at <= settings.session_max_age


def check_password(settings: Settings, candidate: str) -> bool:
    if not settings.password:
        return True
    return hmac.compare_digest(settings.password.encode(), candidate.encode())
