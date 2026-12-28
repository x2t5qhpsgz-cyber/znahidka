"""Ключи и пароли: шифруются Fernet (AES-128 + HMAC) до записи в базу.

Мастер-ключ лежит отдельно от базы, в файле с правами 0600. Это защищает копию базы
(резервная копия, случайная пересылка), но не от того, кто уже вошёл под вашим пользователем Mac.
"""
from __future__ import annotations

import hashlib
import hmac
import os

from cryptography.fernet import Fernet, InvalidToken

from . import config
from .db import db


def _key() -> bytes:
    path = config.DATA / ".master.key"
    if not path.exists():
        config.DATA.mkdir(parents=True, exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(Fernet.generate_key())
    return path.read_bytes().strip()


def put(name: str, value: str) -> None:
    token = Fernet(_key()).encrypt(value.encode())
    db.run("INSERT INTO secrets(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
           [name, token])


def get(name: str) -> str | None:
    raw = db.scalar("SELECT value FROM secrets WHERE key=?", [name])
    if raw is None:
        return None
    try:
        return Fernet(_key()).decrypt(raw).decode()
    except InvalidToken:
        return None


def delete(name: str) -> None:
    db.run("DELETE FROM secrets WHERE key=?", [name])


def fingerprint(value: str) -> str:
    """Необратимый отпечаток контакта для стоп-листа: сам контакт там не хранится."""
    return hmac.new(_key(), value.strip().lower().encode(), hashlib.sha256).hexdigest()
