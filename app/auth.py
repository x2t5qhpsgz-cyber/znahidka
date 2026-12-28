"""Пароль на вход (по желанию) и защита локального сервера от чужих сайтов."""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import socket
import time

from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from . import vault
from .db import db

COOKIE = "znahidka_session"
LIFETIME = 30 * 86400
LAN = os.environ.get("ZNAHIDKA_LAN") == "1"
_fails: list[float] = []

CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; "
       "frame-ancestors 'none'; base-uri 'none'; form-action 'none'")


def _hash(password: str, salt: bytes) -> str:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**15, r=8, p=1, maxmem=64 * 1024 * 1024).hex()


def has_password() -> bool:
    return vault.get("password") is not None


def set_password(password: str | None) -> None:
    db.run("DELETE FROM sessions")
    if not password:
        vault.delete("password")
        return
    salt = secrets.token_bytes(16)
    vault.put("password", f"{salt.hex()}:{_hash(password, salt)}")


def verify(password: str) -> bool:
    stored = vault.get("password")
    if not stored:
        return True
    salt, digest = stored.split(":")
    return hmac.compare_digest(_hash(password, bytes.fromhex(salt)), digest)


def throttled() -> bool:
    """Не больше 8 неудачных попыток за 10 минут."""
    now = time.time()
    _fails[:] = [t for t in _fails if t > now - 600]
    return len(_fails) >= 8


def failed() -> None:
    _fails.append(time.time())


def new_session() -> str:
    token = secrets.token_urlsafe(32)
    db.run("INSERT INTO sessions(hash,expires) VALUES(?,?)", [hashlib.sha256(token.encode()).hexdigest(), time.time() + LIFETIME])
    return token


def end_session(token: str | None) -> None:
    if token:
        db.run("DELETE FROM sessions WHERE hash=?", [hashlib.sha256(token.encode()).hexdigest()])


def logged_in(request: Request) -> bool:
    if not has_password():
        return True
    token = request.cookies.get(COOKIE)
    return bool(token and db.scalar("SELECT 1 FROM sessions WHERE hash=? AND expires>?", [hashlib.sha256(token.encode()).hexdigest(), time.time()]))


def lan_addresses() -> list[str]:
    out = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))        # пакеты не отправляются, так узнаём адрес в сети
            out.append(s.getsockname()[0])
    except OSError:
        pass
    return out


def cloud_host() -> str | None:
    """Адрес этого приложения в GitHub Codespaces. Чужие адреса того же домена не подходят."""
    name = os.environ.get("CODESPACE_NAME")
    if os.environ.get("CODESPACES") != "true" or not name:
        return None
    return f"{name}-{os.environ.get('PORT', '8765')}.{os.environ.get('GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN', 'app.github.dev')}"


def allowed_hosts() -> set[str]:
    hosts = {"localhost", "127.0.0.1", "[::1]", "testserver"}
    if cloud := cloud_host():
        hosts.add(cloud)
    return hosts | set(lan_addresses()) if LAN else hosts


async def guard(request: Request, call_next) -> Response:
    host = request.headers.get("host", "").rsplit(":", 1)[0] if not request.headers.get("host", "").startswith("[") else "[::1]"
    if host not in allowed_hosts():                       # защита от DNS rebinding
        return JSONResponse({"detail": "Недопустимый адрес"}, 403)
    path = request.url.path
    if path.startswith("/api/"):
        if request.method not in ("GET", "HEAD"):
            origin = request.headers.get("origin")
            # В Codespaces прокси GitHub меняет Host на localhost, а Origin остаётся внешним.
            same = {request.headers.get("host"), cloud_host()} - {None}
            if request.headers.get("x-app") != "1" or (origin and origin.split("//")[-1] not in same):
                return JSONResponse({"detail": "Запрос отклонён"}, 403)
        if path not in ("/api/session", "/api/login") and not logged_in(request):
            return JSONResponse({"detail": "Нужен пароль"}, 401)
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = CSP
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store" if path.startswith("/api/") else "no-cache"
    return response
