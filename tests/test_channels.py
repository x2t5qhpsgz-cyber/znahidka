import asyncio
import json
import time
from email.message import EmailMessage

import httpx
import pytest

from app import channels, leads, manager, settings, vault
from app.channels import email, telegram
from app.db import db

TEXT = "Добрий день! Це Олена, Веб Майстерня. Якщо тема неактуальна, просто дайте знати."


@pytest.fixture
def outbox(monkeypatch, mailbox):
    sent = []

    class SMTP:
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def send_message(self, m): sent.append(m)
    monkeypatch.setattr(email, "_smtp", lambda cfg, pw: SMTP())
    return sent


def draft(lead, channel="email", kind="first", body=TEXT, **kw):
    s = settings.load()
    from app import quality
    return manager.save_message(lead, kind, channel, "Сайт", quality.review_local(body, manager.quality_context(s, lead, kind)), "ai", **kw)


def test_email_carries_identity_and_optout(profile, make_lead, outbox):
    lead = make_lead(email="a@salon.ua")
    mid = draft(lead)
    manager.approve(mid)
    asyncio.run(channels.deliver(mid))
    m = outbox[0]
    text = m.get_content()
    assert m["To"] == "a@salon.ua" and "Веб Майстерня" in text and "комерційна пропозиція" in text and "відписатися" in text and m["List-Unsubscribe"]
    lead = leads.get(lead["id"])
    assert lead["status"] == "first_sent" and lead["first_sent_at"]


def test_unapproved_edited_or_failed_text_cannot_be_sent(profile, make_lead, outbox):
    lead = make_lead(email="a@salon.ua")
    mid = draft(lead)
    with pytest.raises(channels.SendError):
        asyncio.run(channels.deliver(mid))                       # не одобрено
    manager.approve(mid)
    db.update("messages", mid, body="Інший текст")
    with pytest.raises(channels.SendError):
        asyncio.run(channels.deliver(mid))                       # изменено после проверки
    bad = draft(make_lead(email="b@salon.ua"), body="Мы робимо сайти.")
    with pytest.raises(ValueError):
        manager.approve(bad)                                     # не прошло проверку
    assert not outbox


def test_no_second_first_message_and_no_message_after_optout(profile, make_lead, outbox):
    lead = make_lead(email="a@salon.ua")
    one, two = draft(lead), draft(lead)
    manager.approve(one), manager.approve(two)
    asyncio.run(channels.deliver(one))
    with pytest.raises(channels.SendError):
        asyncio.run(channels.deliver(two))
    other = make_lead(email="c@salon.ua")
    mid = draft(other)
    manager.approve(mid)
    leads.suppress(other, "opt_out")
    with pytest.raises(channels.SendError):
        asyncio.run(channels.deliver(mid))
    assert len(outbox) == 1


def test_crash_during_send_never_sends_twice(profile, make_lead, outbox, monkeypatch):
    lead = make_lead(email="a@salon.ua")
    mid = draft(lead)
    manager.approve(mid)
    monkeypatch.setattr(email, "_smtp", lambda *a: (_ for _ in ()).throw(OSError("обрыв")))
    with pytest.raises(channels.SendError):
        asyncio.run(channels.deliver(mid))
    assert db.one("SELECT status FROM messages WHERE id=?", [mid])["status"] == "failed"


@pytest.mark.parametrize("raw,expected", [
    ("Так, цікаво\n\nпн, 28 груд. 2026 р. о 10:00 Олена <me@studio.ua> пише:\n> Добрий день", "Так, цікаво"),
    ("Скільки коштує?\n\nOn Mon, Dec 28, 2026 at 10:00 AM Me <me@studio.ua> wrote:\n> hi", "Скільки коштує?"),
    ("Цікаво\n> " + email.LEGAL, "Цікаво"), ("Цікаво\n" + email.LEGAL, "Цікаво"), ("Ок\n--\nІван", "Ок"),
])
def test_quotes_are_stripped(raw, expected):
    assert email.strip_quote(raw) == expected


class Box:
    """IMAP-сервер с письмами; запоминает, у каких писем скачали тело."""

    def __init__(self, mails): self.mails, self.bodies = mails, []
    def select(self, *a, readonly): assert readonly
    def logout(self): pass

    def uid(self, cmd, *a):
        if cmd == "search":
            return "OK", [b" ".join(str(u).encode() for u in self.mails)]
        uid, what = int(a[0]), a[1]
        if "HEADER" not in what:
            self.bodies.append(uid)
        return "OK", [(b"x", self.mails[uid].as_bytes())]


def mail(sender, text, **headers):
    m = EmailMessage()
    m["From"], m["Message-ID"], m["Date"] = sender, f"<{abs(hash(text))}@x>", "Mon, 28 Dec 2026 10:00:00 +0200"
    for k, v in headers.items():
        m[k.replace("_", "-")] = v
    m.set_content(text)
    return m


def test_only_client_replies_are_read(profile, make_lead, outbox, monkeypatch):
    lead = make_lead(email="a@salon.ua")
    mid = draft(lead)
    manager.approve(mid)
    asyncio.run(channels.deliver(mid))
    ref = db.scalar("SELECT external_id FROM messages WHERE id=?", [mid])
    box = Box({5: mail("bank@bank.ua", "Ваш рахунок"), 6: mail("other@gmail.com", "Так, цікаво", In_Reply_To=ref), 7: mail("a@salon.ua", "Я у відпустці", Auto_Submitted="auto-replied")})
    monkeypatch.setattr(email, "_imap", lambda *a: box)
    got = asyncio.run(email.poll())
    assert [(g[0], g[1]) for g in got] == [(lead["id"], "Так, цікаво")] and box.bodies == [6]
    assert db.get("imap_uid") == 7


@pytest.mark.parametrize("text,out", [("Будь ласка, не пишіть мені більше", True), ("Відпишіть мене", True), ("СТОП", True), ("відписатися", True),
                                      ("Не пишите сюда", True), ("Цікаво, розкажіть", False), ("Зупинка поруч", False)])
def test_optout_detection(profile, make_lead, text, out):
    lead = make_lead(email="a@salon.ua")
    mid = draft(lead)
    asyncio.run(manager.receive(lead["id"], "email", text))
    lead = leads.get(lead["id"])
    assert (lead["status"] == "declined") is out and leads.is_suppressed(leads.lead_fingerprints(lead)) is out
    assert db.scalar("SELECT status FROM messages WHERE id=?", [mid]) == "rejected"


# --- Telegram -----------------------------------------------------------------------------------
@pytest.fixture
def tg():
    calls = []

    def handler(request):
        method = request.url.path.split("/")[-1]
        calls.append((method, json.loads(request.content)))
        result = {"getMe": {"username": "studio_bot", "can_connect_to_business": True}, "sendMessage": {"message_id": 77}}.get(method, [])
        return httpx.Response(200, json={"ok": True, "result": result})
    telegram.transport = httpx.MockTransport(handler)
    asyncio.run(telegram.connect("12345:" + "a" * 30))
    calls.clear()
    return calls


def update(**kw):
    return asyncio.run(telegram.handle({"update_id": 1, **kw}))


def msg(sender, text, chat=500, mid=1, **kw):
    return {"message_id": mid, "date": time.time(), "from": {"id": sender}, "chat": {"id": chat, "type": "private"}, "text": text, "business_connection_id": "bc", **kw}


def link_owner():
    code = telegram.state()["link_code"]
    update(message=msg(1, f"/start {code}", chat=1))
    update(business_connection={"id": "bc", "user": {"id": 1}, "is_enabled": True, "rights": {"can_reply": True}})


def test_telegram_only_owner_can_link(tg):
    update(message=msg(666, "/start wrong", chat=666))
    assert telegram.state()["owner_id"] is None
    link_owner()
    update(business_connection={"id": "evil", "user": {"id": 666}, "is_enabled": True, "rights": {"can_reply": True}})
    assert telegram.state()["owner_id"] == 1 and telegram.state()["connection"]["id"] == "bc"


def test_telegram_private_chats_are_ignored_and_client_is_matched_by_text(tg, profile, make_lead):
    link_owner()
    lead = make_lead()
    mid = draft(lead, "telegram")
    assert manager.approve(mid) == "ready"                                # первое сообщение бот отправить не может
    assert update(business_message=msg(900, "Мамо, привіт", chat=900)) is None
    update(business_message=msg(1, TEXT, chat=500))                       # владелец отправил текст сам
    assert db.scalar("SELECT status FROM messages WHERE id=?", [mid]) == "sent"
    got = update(business_message=msg(500, "Цікаво", chat=500, mid=2))
    assert got[:2] == (lead["id"], "Цікаво")
    asyncio.run(manager.receive(got[0], "telegram", got[1], got[2], got[3]))
    assert asyncio.run(manager.receive(got[0], "telegram", got[1], got[2], got[3])) is None      # повтор не задваивается
    lead = leads.get(lead["id"])
    assert channels.can_auto(lead, "telegram")
    leads.update(lead["id"], last_in_at=time.time() - 25 * 3600)
    assert not channels.can_auto(leads.get(lead["id"]), "telegram")       # окно Telegram 24 часа


def test_secrets_are_encrypted(tg):
    raw = (vault.config.DATA / "znahidka.db").read_bytes() + (vault.config.DATA / "znahidka.db-wal").read_bytes()
    assert b"a" * 30 not in raw and vault.get("telegram_token").startswith("12345:")
