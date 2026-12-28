"""Каналы связи. Автоматически отправляют только те, где это официально разрешено."""
from __future__ import annotations

import time

from .. import leads, quality
from ..db import db, event


def can_auto(lead: dict | None, channel: str) -> bool:
    from . import telegram
    if not lead:
        return False
    if channel == "email":
        return bool(db.get("email")) and bool(lead["email"])
    if channel == "telegram":
        return telegram.can_reply(lead)
    return False


class SendError(Exception):
    pass


async def deliver(message_id: int) -> None:
    """Единственный путь отправки. Проверяет, что текст проверен, одобрен и клиент не против."""
    from . import email, telegram
    m = db.one("SELECT * FROM messages WHERE id=?", [message_id])
    if not m or m["status"] != "approved":
        raise SendError("Сообщение не одобрено")
    lead = leads.get(m["lead_id"])
    problem = None
    if m["quality_hash"] != quality.fingerprint(m["body"]):
        problem = "Текст изменился после проверки"
    elif lead["status"] == "declined" or leads.is_suppressed(leads.lead_fingerprints(lead)):
        problem = "Клиент просил не писать"
    elif m["kind"] == "first" and lead["first_sent_at"]:
        problem = "Первое сообщение уже отправлено"
    elif not can_auto(lead, m["channel"]):
        db.update("messages", message_id, status="ready")
        raise SendError("Канал недоступен для автоматической отправки: отправьте вручную")
    if problem:
        db.update("messages", message_id, status="rejected", error=problem)
        raise SendError(problem)
    # Помечаем до отправки: если приложение упадёт посередине, клиент не получит второе такое же письмо.
    db.update("messages", message_id, status="sending")
    try:
        external = await (email.send(lead, m) if m["channel"] == "email" else telegram.send(lead, m))
    except Exception as e:
        text = str(e)[:300] or type(e).__name__
        db.update("messages", message_id, status="failed", error=text)
        raise SendError(text) from e
    record_sent(message_id, external)


def record_sent(message_id: int, external_id: str | None = None) -> None:
    now = time.time()
    with db.tx():
        m = db.one("SELECT * FROM messages WHERE id=?", [message_id])
        lead = leads.get(m["lead_id"])
        db.update("messages", message_id, status="sent", sent_at=now, external_id=external_id, error=None)
        patch: dict = {"last_out_at": now, "channel": m["channel"]}
        if not lead["first_sent_at"]:
            patch["first_sent_at"] = now
        if m["kind"] == "followup":
            patch["followups"] = lead["followups"] + 1
        leads.update(lead["id"], **patch)
        event("sent", lead["id"], channel=m["channel"], kind=m["kind"])
        if m["kind"] in ("first", "manual") and lead["status"] == "new":
            leads.set_status(lead["id"], "first_sent")
        elif m["kind"] == "followup" and lead["status"] == "first_sent":
            leads.set_status(lead["id"], "waiting")
