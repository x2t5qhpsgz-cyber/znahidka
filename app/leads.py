"""CRM: приём найденных компаний, статусы, стоп-лист, статистика."""
from __future__ import annotations

import json
import re
import time
from datetime import datetime, timedelta
from urllib.parse import parse_qs, quote, urlsplit

from . import config, settings as settings_mod, vault
from .ai import day_start
from .db import db, event
from .site_audit import Audit
from .sources.base import Candidate

MOBILE = {"39", "50", "63", "66", "67", "68", "73", "77", "91", "92", "93", "94", "95", "96", "97", "98", "99"}
JSON_FIELDS = ("site_findings", "analysis", "thread")
OPEN_STATUSES = ("first_sent", "waiting", "negotiating", "interested")


# --- нормализация контактов ----------------------------------------------------
def norm_phone(raw: str | None) -> str | None:
    if not raw:
        return None
    d = re.sub(r"\D", "", re.split(r"[,;/]", raw)[0])
    if len(d) == 10 and d.startswith("0"):
        d = "38" + d
    elif len(d) == 11 and d.startswith("80"):
        d = "3" + d
    elif len(d) == 9 and not d.startswith("0"):
        d = "380" + d
    return "+" + d if len(d) == 12 and d.startswith("380") else None


def is_mobile(phone: str | None) -> bool:
    return bool(phone) and phone[4:6] in MOBILE


def norm_email(raw: str | None) -> str | None:
    raw = (raw or "").strip().lower().removeprefix("mailto:").split("?")[0]
    if not re.fullmatch(r"[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,10}", raw):
        return None
    return None if re.search(r"\.(ru|su|by)$|@yandex\.", raw) else raw     # эти почтовые службы в Украине заблокированы


def handle(raw: str | None, network: str) -> str | None:
    """Ссылка или @имя -> имя профиля."""
    raw = (raw or "").strip()
    if not raw:
        return None
    if "/" in raw or "." in raw and network != "instagram":
        p = urlsplit(raw if "//" in raw else "https://" + raw)
        if network == "facebook" and p.path.startswith("/profile.php"):
            return (parse_qs(p.query).get("id") or [None])[0]
        parts = [x for x in p.path.split("/") if x]
        if network == "facebook" and parts and parts[0] in ("p", "pages", "people"):
            tail = parts[-1]
            m = re.search(r"(\d{6,})$", tail)
            return m.group(1) if m else tail
        name = parts[0] if parts else ""
    else:
        name = raw
    name = name.lstrip("@")
    ok = {"instagram": r"[A-Za-z0-9._]{1,30}", "facebook": r"[A-Za-z0-9.\-]{2,80}", "telegram": r"[A-Za-z][A-Za-z0-9_]{3,31}"}[network]
    if name.lower() in {"p", "reel", "reels", "explore", "stories", "share", "sharer", "s", "joinchat", "home", "watch", "groups"}:
        return None
    return name if re.fullmatch(ok, name) else None


def norm_name(name: str) -> str:
    return re.sub(r"[^a-zа-яёєіїґ0-9]+", " ", name.lower()).strip()


def clean_name(name: str | None) -> str | None:
    """«"Салон краси "Врода""» -> «Салон краси «Врода»»."""
    if not name:
        return None
    n = re.sub(r"\s+", " ", re.sub(r"[“”„‟″]|&quot;", '"', name)).strip(" ,.;")
    if n.count('"') >= 2 and n[0] == n[-1] == '"':
        n = n[1:-1].strip()
        if n.count('"') % 2:                         # закрывающая кавычка вложенного названия стояла в самом конце
            n += '"'
    n = re.sub(r'"([^"]+)"', r"«\1»", n).replace('"', "")
    return re.sub(r"«\s*([^»]*?)\s*»", r"«\1»", n).strip() or None


def fingerprints(name: str | None, city: str | None, **contacts: str | None) -> list[str]:
    out = [vault.fingerprint(f"{k}:{v.lower()}") for k, v in contacts.items() if v]
    if name and norm_name(name):
        out.append(vault.fingerprint(f"name:{norm_name(name)}|{city or ''}"))
    return out


def lead_fingerprints(lead: dict) -> list[str]:
    fps = fingerprints(lead["name"], lead["city"], email=lead["email"], phone=lead["phone"],
                       instagram=lead["instagram"], facebook=lead["facebook"], telegram=lead["telegram"])
    if lead.get("dedupe"):
        fps.append(lead["dedupe"])
    if lead.get("source_ref"):
        fps.append(vault.fingerprint(f"ref:{lead['source']}:{lead['source_ref']}"))
    return list(dict.fromkeys(fps))


def is_suppressed(fps: list[str]) -> bool:
    if not fps:
        return False
    return bool(db.scalar(f"SELECT 1 FROM suppressed WHERE hash IN ({','.join('?' * len(fps))}) LIMIT 1", fps))


def suppress(lead: dict, reason: str) -> None:
    for h in lead_fingerprints(lead):
        db.run("INSERT OR IGNORE INTO suppressed(hash,ts,reason) VALUES(?,?,?)", [h, time.time(), reason])


# --- чтение ------------------------------------------------------------------------
def decode(row: dict | None) -> dict | None:
    if row:
        for f in JSON_FIELDS:
            if isinstance(row.get(f), str):
                row[f] = json.loads(row[f])
    return row


def get(lead_id: int) -> dict | None:
    return decode(db.one("SELECT * FROM leads WHERE id=?", [lead_id]))


def update(lead_id: int, **values) -> None:
    for f in JSON_FIELDS:
        if f in values and not isinstance(values[f], str):
            values[f] = json.dumps(values[f], ensure_ascii=False)
    db.update("leads", lead_id, updated_at=time.time(), **values)


def messages(lead_id: int) -> list[dict]:
    rows = db.all("SELECT * FROM messages WHERE lead_id=? ORDER BY COALESCE(sent_at, created_at), id", [lead_id])
    for r in rows:
        r["quality"] = json.loads(r["quality"])
    return rows


def query(status: str = "", site: str = "leads", city: str = "", category: str = "", q: str = "",
          page: int = 1, size: int = 25, sort: str = "new") -> dict:
    where, args = ["1=1"], []
    if status:
        where.append("status=?"); args.append(status)
    if site == "leads":
        where.append(f"(site_status IN ({','.join('?' * len(config.SITE_LEAD))}) OR status<>'new' OR source='manual')"); args += config.SITE_LEAD
    elif site:
        where.append("site_status=?"); args.append(site)
    if city:
        where.append("city=?"); args.append(city)
    if category:
        where.append("category=?"); args.append(category)
    if q:
        like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        # SQLite не знает регистра кириллицы, поэтому ищем и вариант с заглавной буквы.
        alt = "%" + like[1:2].upper() + like[2:]
        where.append("(" + " OR ".join(f"{c} LIKE ? ESCAPE '\\'" for c in ("name", "name", "phone", "email", "instagram", "notes")) + ")")
        args += [like, alt, like, like, like, like]
    cond = " AND ".join(where)
    order = {"new": "created_at DESC", "interest": "interest DESC, updated_at DESC", "updated": "updated_at DESC", "name": "name"}.get(sort, "created_at DESC")
    total = db.scalar(f"SELECT count(*) FROM leads WHERE {cond}", args)
    rows = [decode(r) for r in db.all(f"SELECT * FROM leads WHERE {cond} ORDER BY {order}, id DESC LIMIT ? OFFSET ?",
                                      [*args, size, (max(page, 1) - 1) * size])]
    return {"items": rows, "total": total, "page": page, "pages": max(1, -(-total // size))}


# --- приём новых компаний ---------------------------------------------------------------
def duplicate(c: Candidate) -> bool:
    phone, email = norm_phone(c.phone), norm_email(c.email)
    name_fp = fingerprints(c.name, c.city)
    if name_fp and db.scalar("SELECT 1 FROM leads WHERE dedupe=?", [name_fp[-1]]):
        return True
    if email and db.scalar("SELECT 1 FROM leads WHERE email=?", [email]):
        return True
    return bool(phone and db.scalar("SELECT 1 FROM leads WHERE phone=? AND name IS NOT NULL", [phone]))


def reachable(c: Candidate) -> bool:
    return bool(norm_email(c.email) or norm_phone(c.phone) or handle(c.instagram, "instagram")
                or handle(c.facebook, "facebook") or handle(c.telegram, "telegram") or c.olx)


def add(c: Candidate, audit: Audit, *, verified: bool = False, notes: str = "") -> int | None:
    """Сохраняет компанию. None, если она уже есть или попросила не писать."""
    extra = audit.contacts or {}
    c.name = clean_name(c.name) or c.name
    contacts = {
        "email": norm_email(c.email) or norm_email(extra.get("email")),
        "phone": norm_phone(c.phone) or norm_phone(extra.get("phone")),
        "instagram": handle(c.instagram, "instagram") or handle(extra.get("instagram"), "instagram"),
        "facebook": handle(c.facebook, "facebook") or handle(extra.get("facebook"), "facebook"),
        "telegram": handle(c.telegram, "telegram") or handle(extra.get("telegram"), "telegram"),
    }
    if audit.status == "social" and audit.url and "instagram.com" in audit.url:
        contacts["instagram"] = contacts["instagram"] or handle(audit.url, "instagram")
    fps = fingerprints(c.name, c.city, **contacts) + [vault.fingerprint(f"ref:{c.source}:{c.ref}")]
    if is_suppressed(fps):
        return None
    now = time.time()
    keep = not c.ephemeral        # данные Google Maps не записываем, кроме place_id
    with db.tx():
        if duplicate(c):
            return None
        lead_id = db.insert(
            "leads", created_at=now, updated_at=now, source=c.source, source_ref=c.ref or None,
            source_url=c.url if keep else None, dedupe=fingerprints(c.name, c.city)[-1] if c.name else None,
            name=c.name if keep else None, city=c.city, category=c.category, address=c.address if keep else None,
            website=(audit.url or c.website) if keep else None, site_status=audit.status, site_score=audit.score,
            site_findings=json.dumps(audit.findings, ensure_ascii=False),
            verified=int(verified or audit.status in ("outdated", "dead", "ok")),
            email=contacts["email"], phone=contacts["phone"] if keep else norm_phone(extra.get("phone")),
            instagram=contacts["instagram"], facebook=contacts["facebook"], telegram=contacts["telegram"], olx=c.olx,
            estimated_value=estimate(c.category), notes=notes,
            analysis=json.dumps({"about": c.note} if c.note else {}, ensure_ascii=False),
        )
        event("found", lead_id, source=c.source)
        if audit.status in config.SITE_LEAD:
            event("no_site", lead_id, site=audit.status)
    return lead_id


def estimate(category: str | None, service_name: str | None = None) -> int | None:
    s = settings_mod.load()
    if not s.services:
        return None
    pick = next((x for x in s.services if service_name and x.name.lower() == service_name.lower()), None)
    if not pick and category == "shop":
        pick = next((x for x in s.services if "магазин" in x.name.lower()), None)
    pick = pick or s.services[min(1, len(s.services) - 1)]
    value = (pick.price_from + (pick.price_to or pick.price_from)) // 2
    return max(s.min_price, min(value, s.max_price)) if s.max_price else value


def set_status(lead_id: int, status: str, **extra) -> None:
    lead = get(lead_id)
    if not lead or status not in config.STATUSES:
        return
    if lead["status"] != status:
        event("status", lead_id, old=lead["status"], new=status)
        if status == "interested":
            event("interested", lead_id)
        elif status == "won":
            event("won", lead_id, value=extra.get("deal_value") or lead["deal_value"] or lead["estimated_value"])
    update(lead_id, status=status, **extra)
    if status in ("declined", "won"):
        db.run("UPDATE messages SET status='rejected', error='Диалог закрыт' WHERE lead_id=? AND direction='out' "
               "AND status IN ('pending','approved','ready')", [lead_id])


def delete(lead_id: int, *, forget: bool) -> bool:
    """Удаляет клиента и всю переписку. forget=False добавляет в стоп-лист, чтобы поиск не нашёл его снова."""
    lead = get(lead_id)
    if not lead:
        return False
    with db.tx():
        if not forget:
            suppress(lead, "deleted")
        db.run("DELETE FROM notifications WHERE lead_id=?", [lead_id])
        db.run("UPDATE events SET lead_id=NULL, data='{}' WHERE lead_id=?", [lead_id])
        db.run("DELETE FROM leads WHERE id=?", [lead_id])
    return True


# --- ссылки для ручной отправки ----------------------------------------------------------------
def contact_link(lead: dict, channel: str, text: str = "", subject: str = "") -> str | None:
    t = quote(text, safe="")
    phone = (lead["phone"] or "").lstrip("+") if is_mobile(lead["phone"]) else ""
    if channel == "email" and lead["email"]:
        return f"mailto:{lead['email']}?subject={quote(subject or '', safe='')}&body={t}"
    if channel == "telegram":
        if lead["telegram"]:
            return f"https://t.me/{lead['telegram']}?text={t}"
        return f"https://t.me/+{phone}?text={t}" if phone else None
    if channel == "instagram" and lead["instagram"]:
        return f"https://ig.me/m/{lead['instagram']}"
    if channel == "facebook" and lead["facebook"]:
        return f"https://m.me/{lead['facebook']}"
    if channel == "viber" and phone:
        return f"viber://chat?number=%2B{phone}"
    if channel == "whatsapp" and phone:
        return f"https://wa.me/{phone}?text={t}"
    if channel == "olx" and lead["olx"]:
        return lead["olx"] if lead["olx"].startswith("http") else "https://" + lead["olx"]
    return None


def channels_for(lead: dict) -> list[str]:
    """Каналы, которыми можно связаться с этой компанией, в порядке предпочтения."""
    enabled = settings_mod.load().channels
    email_ready = bool(db.get("email"))
    order = ["email"] if email_ready else []
    if lead["telegram"]:
        order.append("telegram")
    order += ["instagram", "facebook", "viber", "whatsapp", "telegram", "olx", "email"]
    return [c for c in dict.fromkeys(order) if c in enabled and contact_link(lead, c)]


# --- статистика -------------------------------------------------------------------------------------
def dashboard(period: str) -> dict:
    now = datetime.now(config.TZ)
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if period == "day":
        starts = [today + timedelta(hours=h) for h in range(0, 24)]
        labels = [s.strftime("%H:00") for s in starts]
        end = today + timedelta(days=1)
        prev = today - timedelta(days=1)
    else:
        n = 7 if period == "week" else 30
        starts = [today - timedelta(days=n - 1 - i) for i in range(n)]
        labels = [s.strftime("%d.%m") for s in starts]
        end = today + timedelta(days=1)
        prev = starts[0] - timedelta(days=n)
    edges = [s.timestamp() for s in starts] + [end.timestamp()]
    series: dict[str, list[int]] = {}
    kinds = ("found", "no_site", "sent", "reply", "interested", "won")
    for kind in kinds:
        buckets = [0] * len(starts)
        for (ts,) in ((r["ts"],) for r in db.all("SELECT ts FROM events WHERE type=? AND ts>=? AND ts<?", [kind, edges[0], edges[-1]])):
            i = next(i for i in range(len(starts)) if ts < edges[i + 1])
            buckets[i] += 1
        series[kind] = buckets
    current = {k: sum(v) for k, v in series.items()}
    # Сравниваем с таким же отрезком прошлого периода, чтобы неполный день не выглядел падением.
    span = now.timestamp() - edges[0]
    previous = {k: db.scalar("SELECT count(*) FROM events WHERE type=? AND ts>=? AND ts<?",
                             [k, prev.timestamp(), prev.timestamp() + span]) for k in kinds}
    count = lambda sql, a=(): db.scalar(sql, a) or 0
    marks = ",".join("?" * len(config.SITE_LEAD))
    totals = {
        "found": count("SELECT count(*) FROM events WHERE type='found'"),
        "no_site": count("SELECT count(*) FROM events WHERE type='no_site'"),
        "sent": count("SELECT count(*) FROM events WHERE type='sent'"),
        "reply": count("SELECT count(*) FROM events WHERE type='reply'"),
        "interested": count("SELECT count(*) FROM leads WHERE status='interested'"),
        "won": count("SELECT count(*) FROM leads WHERE status='won'"),
    }
    funnel = [
        {"key": "found", "label": "Найдено", "value": totals["found"]},
        {"key": "no_site", "label": "Нужен сайт", "value": totals["no_site"]},
        {"key": "contacted", "label": "Написали", "value": count("SELECT count(*) FROM leads WHERE first_sent_at IS NOT NULL")},
        {"key": "replied", "label": "Ответили", "value": count("SELECT count(*) FROM leads WHERE last_in_at IS NOT NULL")},
        {"key": "interested", "label": "Заинтересованы", "value": count("SELECT count(*) FROM leads WHERE status IN ('interested','won')")},
        {"key": "won", "label": "Сделки", "value": totals["won"]},
    ]
    money = {
        "potential": count("SELECT SUM(estimated_value) FROM leads WHERE status IN ('negotiating','interested')"),
        "potential_count": count("SELECT count(*) FROM leads WHERE status IN ('negotiating','interested')"),
        "won": count("SELECT SUM(COALESCE(deal_value, estimated_value)) FROM leads WHERE status='won'"),
        "ready_pool": count(f"SELECT count(*) FROM leads WHERE status='new' AND site_status IN ({marks})", config.SITE_LEAD),
    }
    return {"period": period, "labels": labels, "series": series, "current": current, "previous": previous,
            "totals": totals, "funnel": funnel, "money": money, "activity": activity()}


def activity(limit: int = 14) -> list[dict]:
    rows = db.all("""SELECT e.id, e.ts, e.type, e.lead_id, e.data, l.name, l.city, l.source, l.site_status FROM events e
                     LEFT JOIN leads l ON l.id=e.lead_id WHERE e.type IN ('found','sent','reply','interested','won','search_error','declined')
                     AND (e.type<>'found' OR l.site_status<>'ok') ORDER BY e.id DESC LIMIT ?""", [limit])
    for r in rows:
        r["data"] = json.loads(r["data"])
    return rows


def found_today() -> int:
    return db.scalar("SELECT count(*) FROM events WHERE type='no_site' AND ts>=?", [day_start()]) or 0


def first_sent_today() -> int:
    return db.scalar("SELECT count(*) FROM messages WHERE kind='first' AND status='sent' AND sent_at>=?", [day_start()]) or 0
