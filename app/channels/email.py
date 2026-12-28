"""Почта: отправка через ваш ящик (SMTP) и чтение ответов (IMAP).

Из ящика читаются только ответы компаний, которым вы писали: сначала заголовки, тело — лишь при совпадении.
Остальные письма приложение не загружает и не сохраняет.
"""
from __future__ import annotations

import asyncio
import email
import email.policy
import imaplib
import re
import smtplib
import ssl
from datetime import datetime, timedelta
from email.message import EmailMessage
from email.utils import formataddr, make_msgid, parseaddr, parsedate_to_datetime

from .. import settings as settings_mod, vault
from ..db import db

PRESETS = {
    "gmail.com": ("smtp.gmail.com", 465, "imap.gmail.com", 993),
    "ukr.net": ("smtp.ukr.net", 465, "imap.ukr.net", 993),
    "i.ua": ("smtp.i.ua", 465, "imap.i.ua", 993),
    "icloud.com": ("smtp.mail.me.com", 587, "imap.mail.me.com", 993),
}
TIMEOUT = 25
LEGAL = "Це комерційна пропозиція. Щоб більше не отримувати листів, надішліть у відповідь «відписатися»."


class EmailError(Exception):
    pass


def _smtp(cfg: dict, password: str) -> smtplib.SMTP:
    ctx = ssl.create_default_context()
    if cfg["smtp_port"] == 465:
        s: smtplib.SMTP = smtplib.SMTP_SSL(cfg["smtp_host"], 465, timeout=TIMEOUT, context=ctx)
    else:
        s = smtplib.SMTP(cfg["smtp_host"], cfg["smtp_port"], timeout=TIMEOUT)
        s.starttls(context=ctx)
    s.login(cfg["address"], password)
    return s


def _imap(cfg: dict, password: str) -> imaplib.IMAP4_SSL:
    m = imaplib.IMAP4_SSL(cfg["imap_host"], cfg["imap_port"], timeout=TIMEOUT, ssl_context=ssl.create_default_context())
    m.login(cfg["address"], password)
    return m


def _check(cfg: dict, password: str) -> None:
    try:
        _smtp(cfg, password).quit()
    except smtplib.SMTPAuthenticationError as e:
        raise EmailError("Почта не приняла пароль. Нужен «пароль приложения», а не обычный пароль от почты") from e
    except (OSError, smtplib.SMTPException) as e:
        raise EmailError(f"Не удалось подключиться к серверу отправки: {e}") from e
    try:
        _imap(cfg, password).logout()
    except imaplib.IMAP4.error as e:
        raise EmailError("Сервер входящих писем не принял вход: проверьте, что доступ IMAP включён") from e
    except OSError as e:
        raise EmailError(f"Не удалось подключиться к серверу входящих писем: {e}") from e


async def connect(cfg: dict, password: str) -> None:
    await asyncio.to_thread(_check, cfg, password)
    vault.put("email_password", password)
    db.put("email", cfg)
    db.put("imap_uid", None)


def disconnect() -> None:
    vault.delete("email_password")
    db.put("email", None)
    db.put("imap_uid", None)


def footer(first: bool) -> str:
    """Подпись и обязательные по закону сведения об отправителе."""
    s = settings_mod.load()
    lines = [s.sender_name, s.company_name, s.company_contacts]
    text = "\n\n--\n" + "\n".join(x for x in lines if x)
    if first:
        text += "\n\n" + LEGAL
    return text


def build(lead: dict, m: dict, cfg: dict) -> EmailMessage:
    s = settings_mod.load()
    msg = EmailMessage()
    clean = lambda v: re.sub(r"[\r\n]+", " ", v or "").strip()
    msg["From"] = formataddr((clean(f"{s.sender_name}, {s.company_name}".strip(", ")), cfg["address"]))
    msg["To"] = lead["email"]
    msg["Subject"] = clean(m["subject"]) or f"Сайт для «{clean(lead['name'])}»"
    msg["Message-ID"] = make_msgid(domain=cfg["address"].split("@")[1])
    msg["List-Unsubscribe"] = f"<mailto:{cfg['address']}?subject=unsubscribe>"
    refs = [r["external_id"] for r in db.all(
        "SELECT external_id FROM messages WHERE lead_id=? AND channel='email' AND external_id IS NOT NULL ORDER BY id", [lead["id"]])]
    if refs:
        msg["In-Reply-To"], msg["References"] = refs[-1], " ".join(refs[-10:])
    msg.set_content(m["body"] + footer(m["kind"] in ("first", "followup")))
    return msg


async def send(lead: dict, m: dict) -> str:
    cfg, password = db.get("email"), vault.get("email_password")
    if not cfg or not password:
        raise EmailError("Почта не подключена")
    msg = build(lead, m, cfg)

    def work() -> None:
        with _smtp(cfg, password) as s:
            s.send_message(msg)

    await asyncio.to_thread(work)
    return str(msg["Message-ID"])


# --- входящие --------------------------------------------------------------------------
def strip_quote(text: str) -> str:
    """Оставляет только новый текст ответа, без цитаты прошлого письма."""
    text = text.replace(LEGAL, "")          # наша же фраза «відписатися» в цитате не означает отказ
    out = []
    for line in text.replace("\r\n", "\n").split("\n"):
        if re.match(r"\s*>", line) or re.match(r"\s*-{2,}\s*(Original|Forwarded|Пересл|Исходн|Початков|Оригінал)", line, re.I) \
                or re.match(r"\s*(On|пн|вт|ср|чт|пт|сб|нд|вс|\d{1,2})\b.{0,120}(wrote|пише|пишет|написа\w+)\s*:\s*$", line, re.I) \
                or re.match(r"\s*(From|Від|От)\s*:.+@", line, re.I):
            break
        if line.strip() in ("--", "—"):
            break
        out.append(line)
    text = "\n".join(out)
    # Почтовые программы переносят строку «X пише:» на две
    text = re.sub(r"\n[^\n]*<[^>\n]+@[^>\n]+>\s*(?:пише|пишет|wrote)?:?\s*$", "", text.rstrip())
    return text.strip()


def plain(msg: email.message.EmailMessage) -> str:
    part = msg.get_body(preferencelist=("plain", "html"))
    if part is None:
        return ""
    text = part.get_content()
    if part.get_content_type() == "text/html":
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(text, "html.parser")
        for q in soup.select("blockquote, .gmail_quote, style, script"):
            q.decompose()
        for br in soup.find_all(["br", "p", "div"]):
            br.append("\n")
        text = soup.get_text()
    return strip_quote(text)


def match(headers: email.message.Message) -> int | None:
    """Находит клиента по цепочке письма или по адресу отправителя."""
    refs = re.findall(r"<[^>]+>", f"{headers.get('In-Reply-To', '')} {headers.get('References', '')}")
    for ref in reversed(refs):
        hit = db.scalar("SELECT lead_id FROM messages WHERE channel='email' AND direction='out' AND external_id=?", [ref])
        if hit:
            return hit
    sender = parseaddr(headers.get("From", ""))[1].lower()
    return db.scalar("SELECT id FROM leads WHERE email=? AND first_sent_at IS NOT NULL", [sender]) if sender else None


def _fetch() -> list[tuple[int, str, str, float | None]]:
    cfg, password = db.get("email"), vault.get("email_password")
    if not cfg or not password:
        return []
    box = _imap(cfg, password)
    found = []
    try:
        box.select("INBOX", readonly=True)            # ничего не помечаем прочитанным
        last = db.get("imap_uid")
        if last:
            _, data = box.uid("search", None, f"UID {last + 1}:*")
        else:
            since = (datetime.now() - timedelta(days=3)).strftime("%d-%b-%Y")
            _, data = box.uid("search", None, f"SINCE {since}")
        uids = [int(u) for u in (data[0] or b"").split() if not last or int(u) > last]
        for uid in uids[-300:]:
            _, h = box.uid("fetch", str(uid), "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT IN-REPLY-TO REFERENCES MESSAGE-ID AUTO-SUBMITTED DATE)])")
            if not h or not isinstance(h[0], tuple):
                continue
            headers = email.message_from_bytes(h[0][1], policy=email.policy.default)
            lead_id = match(headers)
            if not lead_id or "auto" in str(headers.get("Auto-Submitted", "")).lower():
                continue
            _, b = box.uid("fetch", str(uid), "(BODY.PEEK[])")
            full = email.message_from_bytes(b[0][1], policy=email.policy.default)
            try:
                ts = parsedate_to_datetime(headers["Date"]).timestamp()
            except (TypeError, ValueError):
                ts = None
            body = plain(full)
            if not body and "unsubscribe" in str(headers.get("Subject", "")).lower():
                body = "unsubscribe"
            found.append((lead_id, body, str(headers.get("Message-ID") or f"uid-{uid}"), ts))
        if uids:
            db.put("imap_uid", max(uids))
    finally:
        try:
            box.logout()
        except (OSError, imaplib.IMAP4.error):
            pass
    return found


async def poll() -> list[tuple[int, str, str, float | None]]:
    try:
        return await asyncio.to_thread(_fetch)
    except (imaplib.IMAP4.error, OSError) as e:
        raise EmailError(f"Не удалось прочитать почту: {e}") from e
