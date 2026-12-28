"""Telegram через официальный Bot API.

Бот не может первым написать незнакомому человеку, это правило Telegram. Поэтому:
  • первое сообщение вы отправляете сами одним нажатием (текст уже подставлен);
  • если бот подключён к вашему аккаунту в режиме Secretary Mode, он узнаёт это сообщение по тексту,
    связывает чат с клиентом и дальше отвечает от вашего имени, пока диалог активен (24 часа);
  • туда же приходят уведомления для вас.
Сообщения от людей, которых нет в CRM, бот не читает дальше проверки и не сохраняет.
"""
from __future__ import annotations

import secrets
import time

import httpx

from .. import leads, vault
from ..db import db

transport: httpx.AsyncBaseTransport | None = None     # подменяется в тестах
UPDATES = ["message", "business_connection", "business_message"]


class TelegramError(Exception):
    pass


async def call(method: str, token: str | None = None, timeout: float = 20, **params):
    token = token or vault.get("telegram_token")
    if not token:
        raise TelegramError("Telegram не подключён")
    async with httpx.AsyncClient(timeout=timeout, transport=transport) as c:
        try:
            r = await c.post(f"https://api.telegram.org/bot{token}/{method}", json=params)
            data = r.json()
        except (httpx.HTTPError, ValueError) as e:
            raise TelegramError("Нет связи с Telegram") from e     # без адреса: в нём токен
    if not data.get("ok"):
        raise TelegramError(data.get("description", "ошибка Telegram"))
    return data["result"]


async def connect(token: str) -> dict:
    me = await call("getMe", token=token)
    vault.put("telegram_token", token)
    db.put("telegram", {"username": me["username"], "can_business": me.get("can_connect_to_business", False),
                        "link_code": secrets.token_urlsafe(12), "owner_id": None, "owner_chat": None, "connection": None, "offset": 0})
    return me


def disconnect() -> None:
    vault.delete("telegram_token")
    db.put("telegram", None)


def state() -> dict:
    return db.get("telegram") or {}


def _save(**patch) -> None:
    current = state()
    if current:
        db.put("telegram", {**current, **patch})


def can_reply(lead: dict) -> bool:
    con = state().get("connection") or {}
    chat = lead["thread"].get("telegram_chat")
    return bool(con.get("enabled") and con.get("can_reply") and chat and (lead["last_in_at"] or 0) > time.time() - 24 * 3600)


async def send(lead: dict, m: dict) -> str:
    con = state()["connection"]
    chat = lead["thread"]["telegram_chat"]
    sent = await call("sendMessage", business_connection_id=con["id"], chat_id=chat, text=m["body"],
                      link_preview_options={"is_disabled": True})
    return f"{chat}:{sent['message_id']}"


async def tell_owner(text: str) -> None:
    chat = state().get("owner_chat")
    if not chat:
        return
    try:
        await call("sendMessage", chat_id=chat, text=text)
    except TelegramError:
        pass


def _same(a: str, b: str) -> bool:
    return " ".join(a.split()) == " ".join(b.split())


async def handle(update: dict) -> tuple[int, str, str, float] | None:
    """Обрабатывает одно обновление. Возвращает входящее сообщение клиента, если оно от него."""
    st = state()
    if m := update.get("message"):
        # Личный чат с ботом: только привязка владельца по одноразовому коду.
        if m["chat"]["type"] == "private" and (m.get("text") or "").strip() == f"/start {st.get('link_code')}":
            _save(owner_id=m["from"]["id"], owner_chat=m["chat"]["id"], link_code=secrets.token_urlsafe(12))
            await tell_owner("Готово. Сюда будут приходить уведомления о заинтересованных клиентах.")
        return None
    if con := update.get("business_connection"):
        # Подключить к боту чужой аккаунт может кто угодно, поэтому принимаем только владельца.
        if st.get("owner_id") and con["user"]["id"] == st["owner_id"]:
            _save(connection={"id": con["id"], "enabled": con.get("is_enabled", False),
                              "can_reply": bool((con.get("rights") or {}).get("can_reply"))})
        return None
    m = update.get("business_message")
    con = st.get("connection") or {}
    if not m or not con.get("enabled") or m.get("business_connection_id") != con["id"] or not m.get("text"):
        return None
    chat = m["chat"]["id"]
    if m["from"]["id"] == st["owner_id"]:
        if not m.get("sender_business_bot"):
            _link_outgoing(chat, m)
        return None
    lead_id = _lead_by_chat(chat, m["chat"].get("username"))
    if not lead_id:
        return None                                    # это ваши личные чаты: не сохраняем
    return lead_id, m["text"], f"{chat}:{m['message_id']}", float(m["date"])


def _lead_by_chat(chat: int, username: str | None) -> int | None:
    hit = db.scalar("SELECT id FROM leads WHERE json_extract(thread,'$.telegram_chat')=?", [chat])
    if hit or not username:
        return hit
    hit = db.scalar("SELECT id FROM leads WHERE lower(telegram)=? AND first_sent_at IS NOT NULL", [username.lower()])
    if hit:
        _bind(hit, chat)
    return hit


def _bind(lead_id: int, chat: int) -> None:
    lead = leads.get(lead_id)
    leads.update(lead_id, thread={**lead["thread"], "telegram_chat": chat})


def _link_outgoing(chat: int, m: dict) -> None:
    """Вы отправили подготовленный текст сами: узнаём его и связываем чат с клиентом."""
    from . import record_sent
    for row in db.all("SELECT * FROM messages WHERE channel='telegram' AND direction='out' AND (status='ready' "
                      "OR (status='sent' AND external_id IS NULL AND sent_at>?)) ORDER BY id DESC LIMIT 100", [time.time() - 86400]):
        if _same(row["body"], m["text"]):
            _bind(row["lead_id"], chat)
            ext = f"{chat}:{m['message_id']}"
            if row["status"] == "ready":
                record_sent(row["id"], ext)
            else:
                db.update("messages", row["id"], external_id=ext)
            return


async def poll(wait: int = 25) -> list[tuple[int, str, str, float]]:
    out = []
    for u in await _long_poll(wait):
        try:
            hit = await handle(u)
            if hit:
                out.append(hit)
        finally:
            _save(offset=u["update_id"] + 1)
    return out


async def _long_poll(wait: int):
    token = vault.get("telegram_token")
    if not token:
        raise TelegramError("Telegram не подключён")
    async with httpx.AsyncClient(timeout=wait + 10, transport=transport) as c:
        try:
            r = await c.post(f"https://api.telegram.org/bot{token}/getUpdates",
                             json={"offset": state().get("offset", 0), "timeout": wait, "allowed_updates": UPDATES})
            data = r.json()
        except (httpx.HTTPError, ValueError) as e:
            raise TelegramError("Нет связи с Telegram") from e
    if not data.get("ok"):
        raise TelegramError(data.get("description", "ошибка Telegram"))
    return data["result"]
