"""HTTP API и раздача интерфейса."""
from __future__ import annotations

import csv
import io
import json
import logging
import logging.handlers
import shutil
import time
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError
from starlette.middleware.base import BaseHTTPMiddleware

from . import ai, auth, channels, config, engine, leads, manager, quality, settings as settings_mod, site_audit, vault
from .channels import email, telegram
from .db import db, event
from .sources import google_places
from .sources.base import Candidate, SourceError


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.open()
    handler = logging.handlers.RotatingFileHandler(config.DATA / "app.log", maxBytes=1_000_000, backupCount=2, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(name)s %(levelname)s %(message)s"))
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    for noisy in ("httpx", "httpx2", "httpcore", "anthropic"):       # их адреса запросов содержат токены и данные клиентов
        logging.getLogger(noisy).setLevel(logging.WARNING)
    quality.warm_up()
    engine.start()
    yield
    await engine.stop()
    db.close()


app = FastAPI(title=config.APP_NAME, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(BaseHTTPMiddleware, dispatch=auth.guard)


@app.exception_handler(ValidationError)
async def _validation(_: Request, e: ValidationError):
    first = e.errors()[0]
    field = ".".join(str(x) for x in first["loc"])
    return JSONResponse({"detail": first["msg"].removeprefix("Value error, "), "field": field}, 422)


@app.exception_handler(ai.AIError)
async def _ai(_: Request, e: ai.AIError):
    return JSONResponse({"detail": e.message}, 502)


def bad(message: str, code: int = 400) -> HTTPException:
    return HTTPException(code, message)


def need_lead(lead_id: int) -> dict:
    lead = leads.get(lead_id)
    if not lead:
        raise bad("Клиент не найден", 404)
    return lead


def need_message(message_id: int) -> dict:
    m = db.one("SELECT * FROM messages WHERE id=?", [message_id])
    if not m:
        raise bad("Сообщение не найдено", 404)
    return m


# --- вход ---------------------------------------------------------------------------------
class Login(BaseModel):
    password: str = Field(max_length=200)


@app.get("/api/session")
def session(request: Request):
    return {"locked": not auth.logged_in(request), "has_password": auth.has_password(), "app": config.APP_NAME}


@app.post("/api/login")
def login(body: Login, request: Request, response: Response):
    if auth.throttled():
        raise bad("Слишком много попыток, подождите 10 минут", 429)
    if not auth.verify(body.password):
        auth.failed()
        raise bad("Неверный пароль", 401)
    response.set_cookie(auth.COOKIE, auth.new_session(), max_age=auth.LIFETIME, httponly=True, samesite="strict")
    return {"ok": True}


@app.post("/api/logout")
def logout(request: Request, response: Response):
    auth.end_session(request.cookies.get(auth.COOKIE))
    response.delete_cookie(auth.COOKIE)
    return {"ok": True}


class NewPassword(BaseModel):
    current: str = Field(default="", max_length=200)
    new: str = Field(default="", max_length=200)


@app.post("/api/password")
def password(body: NewPassword, response: Response):
    if not auth.verify(body.current):
        raise bad("Текущий пароль неверный", 403)
    if body.new and len(body.new) < 8:
        raise bad("Пароль должен быть не короче 8 символов")
    if not body.new and auth.LAN:
        raise bad("При доступе с телефона пароль обязателен")
    auth.set_password(body.new or None)
    if body.new:
        response.set_cookie(auth.COOKIE, auth.new_session(), max_age=auth.LIFETIME, httponly=True, samesite="strict")
    return {"has_password": bool(body.new)}


# --- общее состояние --------------------------------------------------------------------------
def connections() -> dict:
    tg = telegram.state()
    mail = db.get("email")
    return {
        "claude": {"connected": ai.available(), "mode": db.get("ai_mode"), "spent": round(ai.spent_today(), 4)},
        "google": {"connected": google_places.available()},
        "email": {"connected": bool(mail), "address": mail["address"] if mail else None},
        "telegram": {
            "connected": bool(tg), "username": tg.get("username"), "can_business": tg.get("can_business"), "owner": bool(tg.get("owner_chat")),
            "link": f"https://t.me/{tg['username']}?start={tg['link_code']}" if tg and not tg.get("owner_chat") else None,
            "business": bool((tg.get("connection") or {}).get("enabled")), "can_reply": bool((tg.get("connection") or {}).get("can_reply")),
        },
        "password": auth.has_password(),
    }


def counts() -> dict:
    return {
        "queue": db.scalar("SELECT count(*) FROM messages WHERE status IN ('pending','ready','failed')"),
        "unread": db.scalar("SELECT count(*) FROM notifications WHERE is_read=0"),
        "human": db.scalar("SELECT count(*) FROM leads WHERE needs_human IS NOT NULL AND status NOT IN ('declined','won')"),
        "found_today": leads.found_today(), "first_today": leads.first_sent_today(),
        "scheduled": db.scalar("SELECT count(*) FROM messages WHERE status='approved'"),
    }


@app.get("/api/pulse")
def pulse():
    s = settings_mod.load()
    start = s.next_start()
    return {
        "rev": db.rev, "engine": engine.state(), "doing": engine.now_doing, "errors": engine.errors, "counts": counts(),
        "working": s.working_now(), "next_start": start.timestamp() if start else None, "connections": connections(), "missing": s.missing(),
        "limits": {"leads_per_day": s.leads_per_day, "first_per_day": s.first_per_day, "budget": s.ai_budget_usd}, "approval": s.approval,
    }


@app.get("/api/bootstrap")
def bootstrap():
    pick = lambda d: [{"key": k, "label": v} for k, v in d.items()]
    return {
        "app": config.APP_NAME, "settings": settings_mod.load().model_dump(), "statuses": pick(config.STATUSES), "sites": pick(config.SITE_STATUSES),
        "sources": pick({k: v for k, v in config.SOURCES.items()}), "channels": pick(config.CHANNELS),
        "cities": [{"key": c.key, "label": c.ru, "uk": c.uk} for c in config.CITIES.values()],
        "categories": [{"key": c.key, "label": c.ru} for c in config.CATEGORIES.values()],
        "placeholders": sorted(settings_mod.PLACEHOLDERS), "defaults": settings_mod.Settings().model_dump(),
        "email_presets": email.PRESETS, "lan": auth.LAN, "cloud": bool(auth.cloud_host()),
    }


class EngineBody(BaseModel):
    search: Literal["running", "paused", "stopped"] | None = None
    ai: Literal["running", "stopped"] | None = None


@app.post("/api/engine")
def set_engine(body: EngineBody):
    if body.ai == "running":
        missing = settings_mod.load().missing()
        if missing:
            raise bad("Сначала заполните профиль: имя, компанию и описание услуг")
    return engine.set_state(**body.model_dump(exclude_none=True))


@app.get("/api/dashboard")
def dashboard(period: Literal["day", "week", "month"] = "week"):
    return {**leads.dashboard(period), "currency": settings_mod.load().currency}


# --- настройки ------------------------------------------------------------------------------------
@app.get("/api/settings")
def get_settings():
    return settings_mod.load()


@app.put("/api/settings")
def put_settings(patch: dict):
    unknown = set(patch) - set(settings_mod.Settings.model_fields)
    if unknown:
        raise bad("Неизвестная настройка")
    return settings_mod.save(patch)


class PreviewBody(BaseModel):
    kind: Literal["first", "followup"] = "first"


@app.post("/api/settings/preview")
def preview(body: PreviewBody):
    """Показывает шаблон на примере и сразу проверяет его."""
    s = settings_mod.load()
    row = db.one("SELECT * FROM leads WHERE name IS NOT NULL AND site_status IN ('none','social','outdated') ORDER BY id DESC LIMIT 1")
    lead = leads.decode(row) or {"name": "Салон «Приклад»", "city": s.cities[0] if s.cities else "kyiv", "category": "beauty", "site_status": "none",
                                 "website": None, "site_findings": [], "address": None}
    text = manager.fill(s.first_template if body.kind == "first" else s.followup_template, s, lead)
    report = quality.review_local(text, manager.quality_context(s, lead, body.kind))
    return {"lead": lead["name"], "report": report}


class CheckBody(BaseModel):
    text: str = Field(max_length=6000)


@app.post("/api/quality/check")
async def check_text(body: CheckBody):
    return await quality.review(body.text, manager.quality_context(settings_mod.load(), None, "manual"))


# --- клиенты -----------------------------------------------------------------------------------------
def present(lead: dict) -> dict:
    """Карточка без служебных полей, со ссылками для связи."""
    lead = dict(lead)
    lead["links"] = {c: link for c in config.CHANNELS if (link := leads.contact_link(lead, c))}
    lead["suppressed"] = leads.is_suppressed(leads.lead_fingerprints(lead)) if lead["status"] == "declined" else False
    for k in ("dedupe", "source_ref", "thread"):
        lead.pop(k, None)
    return lead


@app.get("/api/leads")
async def list_leads(status: str = "", site: str = "leads", city: str = "", category: str = "", q: str = "", page: int = 1, sort: str = "new"):
    result = leads.query(status, site, city, category, q.strip()[:80], page, 25, sort)
    await google_places.hydrate(result["items"])
    result["items"] = [present(l) for l in result["items"]]
    return result


@app.get("/api/leads/{lead_id}")
async def one_lead(lead_id: int):
    need_lead(lead_id)
    return {"lead": present(await manager.live(lead_id)), "messages": [with_link(m) for m in leads.messages(lead_id)]}


class NewLead(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    city: str
    category: str
    website: str = Field(default="", max_length=300)
    phone: str = Field(default="", max_length=60)
    email: str = Field(default="", max_length=200)
    instagram: str = Field(default="", max_length=200)
    facebook: str = Field(default="", max_length=300)
    telegram: str = Field(default="", max_length=200)
    notes: str = Field(default="", max_length=4000)


@app.post("/api/leads")
async def create_lead(body: NewLead):
    if body.city not in config.CITIES or body.category not in config.CATEGORIES:
        raise bad("Выберите город и категорию")
    if body.phone and not leads.norm_phone(body.phone):
        raise bad("Телефон не похож на украинский номер")
    if body.email and not leads.norm_email(body.email):
        raise bad("Проверьте адрес почты")
    c = Candidate(source="manual", ref="", **body.model_dump(exclude={"notes"}))
    audit = await site_audit.audit(body.website) if body.website else site_audit.Audit("none")
    lead_id = leads.add(c, audit, verified=True, notes=body.notes)
    if not lead_id:
        raise bad("Такая компания уже есть или попросила не писать ей", 409)
    return {"id": lead_id}


class LeadPatch(BaseModel):
    status: str | None = None
    interest: int | None = Field(default=None, ge=0, le=100)
    estimated_value: int | None = Field(default=None, ge=0, le=1_000_000_000)
    deal_value: int | None = Field(default=None, ge=0, le=1_000_000_000)
    notes: str | None = Field(default=None, max_length=8000)
    ai_paused: bool | None = None
    needs_human: None = None
    site: Literal["none", "ok"] | None = None
    website: str | None = Field(default=None, max_length=300)
    phone: str | None = Field(default=None, max_length=60)
    email: str | None = Field(default=None, max_length=200)
    instagram: str | None = Field(default=None, max_length=300)
    facebook: str | None = Field(default=None, max_length=300)
    telegram: str | None = Field(default=None, max_length=200)
    name: str | None = Field(default=None, max_length=200)


@app.patch("/api/leads/{lead_id}")
async def patch_lead(lead_id: int, body: LeadPatch):
    need_lead(lead_id)
    data = body.model_dump(exclude_unset=True)
    values: dict = {}
    for k in ("interest", "estimated_value", "deal_value", "notes", "name"):
        if k in data and data[k] is not None:
            values[k] = data[k]
    if "ai_paused" in data:
        values["ai_paused"] = int(bool(data["ai_paused"]))
    if "needs_human" in data:
        values["needs_human"] = None
    if "phone" in data:
        values["phone"] = leads.norm_phone(data["phone"])
        if data["phone"] and not values["phone"]:
            raise bad("Телефон не похож на украинский номер")
    if "email" in data:
        values["email"] = leads.norm_email(data["email"])
        if data["email"] and not values["email"]:
            raise bad("Проверьте адрес почты")
    for net in ("instagram", "facebook", "telegram"):
        if net in data:
            values[net] = leads.handle(data[net], net)
            if data[net] and not values[net]:
                raise bad(f"Не похоже на профиль {config.CHANNELS[net]}")
    if data.get("website"):
        a = await site_audit.audit(data["website"])
        values |= {"website": a.url, "site_status": a.status, "site_score": a.score, "site_findings": a.findings, "verified": 1}
    if data.get("site") == "none":
        values |= {"site_status": "none", "verified": 1}
    if any(k in values for k in ("phone", "email", "instagram", "facebook", "telegram", "name")):
        values["outreach_error"] = None
    if values:
        leads.update(lead_id, **values)
    if data.get("status"):
        if data["status"] not in config.STATUSES:
            raise bad("Неизвестный статус")
        leads.set_status(lead_id, data["status"], **({"deal_value": data["deal_value"]} if data.get("deal_value") is not None else {}))
    return await one_lead(lead_id)


@app.delete("/api/leads/{lead_id}")
def delete_lead(lead_id: int, forget: bool = False):
    if not leads.delete(lead_id, forget=forget):
        raise bad("Клиент не найден", 404)
    return {"ok": True}


@app.post("/api/leads/{lead_id}/unsuppress")
async def unsuppress(lead_id: int):
    lead = need_lead(lead_id)
    for h in leads.lead_fingerprints(lead):
        db.run("DELETE FROM suppressed WHERE hash=?", [h])
    leads.set_status(lead_id, "negotiating" if lead["last_in_at"] else "new")
    return await one_lead(lead_id)


@app.post("/api/leads/{lead_id}/research")
async def research_lead(lead_id: int):
    need_lead(lead_id)
    lead = await manager.live(lead_id)
    if lead["website"] and lead["site_status"] in ("dead", "outdated", "unknown", "ok"):
        a = await site_audit.audit(lead["website"])
        leads.update(lead_id, site_status=a.status, site_score=a.score, site_findings=a.findings, verified=1)
    if ai.available():
        await manager.research(await manager.live(lead_id))
    elif not lead["website"]:
        raise bad("Чтобы AI сам искал сайт компании, подключите Claude")
    return await one_lead(lead_id)


# --- сообщения -----------------------------------------------------------------------------------------------
def with_link(m: dict) -> dict:
    m.pop("quality_hash", None)
    m.pop("external_id", None)
    return m


def ensure_can_write(lead: dict) -> None:
    if leads.is_suppressed(leads.lead_fingerprints(lead)):
        raise bad("Эта компания попросила ей не писать")
    missing = settings_mod.load().missing()
    if {"sender_name", "company_name"} & set(missing):
        raise bad("Сначала укажите в настройках имя и название компании")


class DraftBody(BaseModel):
    kind: Literal["auto", "first", "followup", "reply"] = "auto"


@app.post("/api/leads/{lead_id}/draft")
async def make_draft(lead_id: int, body: DraftBody):
    need_lead(lead_id)
    lead = await manager.live(lead_id)
    ensure_can_write(lead)
    if db.scalar("SELECT 1 FROM messages WHERE lead_id=? AND direction='out' AND status IN ('pending','approved','ready')", [lead_id]):
        raise bad("Черновик для этой компании уже есть")
    kind = body.kind
    if kind == "auto":
        kind = "reply" if lead["last_in_at"] and lead["last_in_at"] > (lead["last_out_at"] or 0) else "followup" if lead["first_sent_at"] else "first"
    if kind == "reply":
        if not ai.available():
            raise bad("Чтобы AI отвечал клиентам, подключите Claude")
        await manager.answer(lead_id)
    else:
        mid = await manager.draft(kind, lead)
        if not mid:
            raise bad("У этой компании нет контакта для выбранных каналов связи")
    return await one_lead(lead_id)


class Compose(BaseModel):
    body: str = Field(min_length=1, max_length=6000)
    channel: str
    subject: str = Field(default="", max_length=200)


@app.post("/api/leads/{lead_id}/messages")
async def compose(lead_id: int, body: Compose):
    """Ваше собственное сообщение. Проверяется так же, как сообщения AI, но без переписывания."""
    need_lead(lead_id)
    lead = await manager.live(lead_id)
    ensure_can_write(lead)
    if not leads.contact_link(lead, body.channel):
        raise bad("У компании нет контакта для этого канала")
    kind = "manual" if lead["first_sent_at"] else "first"
    report = await quality.review(body.body, manager.quality_context(settings_mod.load(), lead, kind), rewrite=False)
    lead["verified"] = 1
    subject = body.subject or (manager.fill(settings_mod.load().email_subject, settings_mod.load(), lead) if body.channel == "email" else None)
    mid = manager.save_message(lead, kind, body.channel, subject, report, "user")
    return {"message": with_link(leads_message(mid)), "report": report}


def leads_message(mid: int) -> dict:
    m = need_message(mid)
    m["quality"] = json.loads(m["quality"])
    return m


class Inbound(BaseModel):
    body: str = Field(min_length=1, max_length=20000)
    channel: str


@app.post("/api/leads/{lead_id}/inbound")
async def inbound(lead_id: int, body: Inbound):
    """Ответ клиента, который вы вставили сами (Instagram, Viber и другие каналы без API)."""
    need_lead(lead_id)
    if body.channel not in config.CHANNELS:
        raise bad("Неизвестный канал")
    await manager.receive(lead_id, body.channel, body.body)
    engine.wake()
    return await one_lead(lead_id)


@app.get("/api/queue")
async def queue():
    rows = db.all("""SELECT * FROM messages WHERE direction='out' AND status IN ('pending','ready','failed','approved')
                     ORDER BY CASE kind WHEN 'reply' THEN 0 WHEN 'manual' THEN 1 WHEN 'followup' THEN 2 ELSE 3 END, created_at""")
    people = await google_places.hydrate([leads.get(i) for i in dict.fromkeys(r["lead_id"] for r in rows)])
    by_id = {p["id"]: present(p) for p in people}
    out = []
    for r in rows:
        r["quality"] = json.loads(r["quality"])
        lead = by_id[r["lead_id"]]
        out.append({**with_link(r), "lead": lead, "auto": channels.can_auto(leads.get(r["lead_id"]), r["channel"])})
    return {"items": out}


class EditMessage(BaseModel):
    body: str | None = Field(default=None, min_length=1, max_length=6000)
    subject: str | None = Field(default=None, max_length=200)
    channel: str | None = None


@app.patch("/api/messages/{message_id}")
async def edit_message(message_id: int, body: EditMessage):
    m = need_message(message_id)
    if m["direction"] != "out" or m["status"] not in ("pending", "ready", "approved", "failed"):
        raise bad("Это сообщение уже нельзя изменить")
    lead = await manager.live(m["lead_id"])
    if body.channel and not leads.contact_link(lead, body.channel):
        raise bad("У компании нет контакта для этого канала")
    s = settings_mod.load()
    text = body.body if body.body is not None else m["body"]
    report = quality.Report(**json.loads(m["quality"]), text=m["body"]) if text == m["body"] and m["quality_hash"] else \
        await quality.review(text, manager.quality_context(s, lead, m["kind"]), rewrite=False)
    channel = body.channel or m["channel"]
    subject = body.subject if body.subject is not None else m["subject"]
    if channel == "email" and not subject:
        subject = manager.fill(s.email_subject, s, lead)
    db.update("messages", message_id, body=report.text, subject=subject if channel == "email" else None, channel=channel, status="pending",
              approved_at=None, error=None, author="user" if text != m["body"] else m["author"],
              quality=json.dumps(report.model_dump(exclude={"text"}), ensure_ascii=False),
              quality_hash=quality.fingerprint(report.text) if report.ok else None)
    return leads_message(message_id)


@app.post("/api/messages/{message_id}/fix")
async def fix_message(message_id: int):
    """AI исправляет найденные ошибки."""
    m = need_message(message_id)
    if m["status"] not in ("pending", "failed"):
        raise bad("Это сообщение уже нельзя изменить")
    if not ai.available():
        raise bad("Автоисправление делает Claude. Подключите его или исправьте текст вручную")
    lead = await manager.live(m["lead_id"])
    report = await quality.review(m["body"], manager.quality_context(settings_mod.load(), lead, m["kind"]))
    db.update("messages", message_id, body=report.text, quality=json.dumps(report.model_dump(exclude={"text"}), ensure_ascii=False),
              quality_hash=quality.fingerprint(report.text) if report.ok else None, status="pending")
    return leads_message(message_id)


@app.post("/api/messages/{message_id}/approve")
def approve_message(message_id: int):
    """Одобрить: сообщение уйдёт в рабочее время, когда AI-менеджер запущен."""
    try:
        status = manager.approve(message_id)
    except ValueError as e:
        raise bad(str(e))
    leads.update(need_message(message_id)["lead_id"], needs_human=None)
    engine.wake()
    return {"status": status}


@app.post("/api/messages/{message_id}/send")
async def send_message(message_id: int):
    """Отправить сейчас, не дожидаясь рабочего времени."""
    m = need_message(message_id)
    if m["status"] in ("pending", "failed"):
        try:
            manager.approve(message_id)
        except ValueError as e:
            raise bad(str(e))
    try:
        await channels.deliver(message_id)
    except channels.SendError as e:
        raise bad(str(e))
    return leads_message(message_id)


@app.post("/api/messages/{message_id}/sent")
def mark_sent(message_id: int):
    """Вы отправили сообщение сами и подтверждаете это."""
    m = need_message(message_id)
    if m["direction"] != "out" or m["status"] != "ready":
        raise bad("Сначала одобрите сообщение")
    channels.record_sent(message_id)
    return leads_message(message_id)


@app.post("/api/messages/{message_id}/reject")
def reject_message(message_id: int):
    m = need_message(message_id)
    if m["direction"] != "out" or m["status"] not in ("pending", "approved", "ready", "failed"):
        raise bad("Это сообщение уже обработано")
    db.update("messages", message_id, status="rejected", error="Отклонено вами")
    return {"ok": True}


@app.post("/api/messages/{message_id}/rewrite")
async def rewrite_message(message_id: int):
    m = need_message(message_id)
    if m["kind"] not in ("first", "followup", "reply") or m["status"] not in ("pending", "ready", "failed"):
        raise bad("Это сообщение нельзя переписать")
    if not ai.available():
        raise bad("Новый вариант пишет Claude. Подключите его в разделе «Подключения»")
    lead = await manager.live(m["lead_id"])
    if m["kind"] == "reply":
        r = await manager.think_reply(lead)
        text, subject = r.text or m["body"], m["subject"]
    else:
        subject, text, _ = await manager.write(m["kind"], lead)
    report = await quality.review(text, manager.quality_context(settings_mod.load(), lead, m["kind"]))
    db.update("messages", message_id, body=report.text, subject=subject if m["channel"] == "email" else None, author="ai", status="pending",
              quality=json.dumps(report.model_dump(exclude={"text"}), ensure_ascii=False),
              quality_hash=quality.fingerprint(report.text) if report.ok else None, error=None)
    return leads_message(message_id)


@app.get("/api/conversations")
async def conversations(filter: Literal["all", "replied", "human"] = "all"):
    cond = {"all": "1=1", "replied": "l.last_in_at IS NOT NULL", "human": "l.needs_human IS NOT NULL AND l.status NOT IN ('declined','won')"}[filter]
    rows = db.all(f"""SELECT l.*, m.body AS last_body, m.direction AS last_direction, COALESCE(m.sent_at, m.created_at) AS last_ts, m.status AS last_status
        FROM leads l JOIN messages m ON m.id=(SELECT id FROM messages x WHERE x.lead_id=l.id AND x.status<>'rejected' ORDER BY COALESCE(x.sent_at,x.created_at) DESC, x.id DESC LIMIT 1)
        WHERE {cond} AND (l.first_sent_at IS NOT NULL OR l.last_in_at IS NOT NULL) ORDER BY last_ts DESC LIMIT 200""")
    rows = await google_places.hydrate([leads.decode(r) for r in rows])
    return {"items": [present(r) for r in rows]}


# --- уведомления ------------------------------------------------------------------------------------------------
@app.get("/api/notifications")
def notifications():
    return {"items": db.all("SELECT * FROM notifications ORDER BY id DESC LIMIT 40")}


@app.post("/api/notifications/read")
def read_notifications():
    db.run("UPDATE notifications SET is_read=1 WHERE is_read=0")
    return {"ok": True}


# --- подключения ----------------------------------------------------------------------------------------------------
class ClaudeBody(BaseModel):
    mode: Literal["key", "profile"]
    key: str = Field(default="", max_length=300)


@app.post("/api/connections/claude")
async def connect_claude(body: ClaudeBody):
    if body.mode == "key" and not body.key.strip():
        raise bad("Вставьте ключ")
    await ai.connect(body.mode, body.key.strip() or None)
    engine.recover("ai")
    engine.blocked.clear()
    engine.wake()
    return connections()


class KeyBody(BaseModel):
    key: str = Field(min_length=10, max_length=300)


@app.post("/api/connections/google")
async def connect_google(body: KeyBody):
    try:
        await google_places.check(body.key.strip())
    except SourceError as e:
        raise bad(e.message)
    vault.put("google_key", body.key.strip())
    engine.blocked.pop("google", None)
    return connections()


class EmailBody(BaseModel):
    address: str = Field(max_length=200)
    password: str = Field(min_length=1, max_length=200)
    smtp_host: str = Field(default="", max_length=200, pattern=r"^[A-Za-z0-9.\-]*$")
    smtp_port: int = Field(default=465, ge=1, le=65535)
    imap_host: str = Field(default="", max_length=200, pattern=r"^[A-Za-z0-9.\-]*$")
    imap_port: int = Field(default=993, ge=1, le=65535)


@app.post("/api/connections/email")
async def connect_email(body: EmailBody):
    address = leads.norm_email(body.address)
    if not address:
        raise bad("Проверьте адрес почты")
    preset = email.PRESETS.get(address.split("@")[1])
    cfg = {"address": address, "smtp_host": body.smtp_host, "smtp_port": body.smtp_port, "imap_host": body.imap_host, "imap_port": body.imap_port}
    if not body.smtp_host and preset:
        cfg |= dict(zip(("smtp_host", "smtp_port", "imap_host", "imap_port"), preset))
    if not cfg["smtp_host"] or not cfg["imap_host"]:
        raise bad("Укажите серверы SMTP и IMAP вашей почты")
    try:
        await email.connect(cfg, body.password.replace(" ", "") if "gmail" in cfg["smtp_host"] else body.password)
    except email.EmailError as e:
        raise bad(str(e))
    engine.recover("email")
    return connections()


class TelegramBody(BaseModel):
    token: str = Field(pattern=r"^\d{5,}:[A-Za-z0-9_\-]{20,}$")


@app.post("/api/connections/telegram")
async def connect_telegram(body: TelegramBody):
    try:
        await telegram.connect(body.token)
    except telegram.TelegramError as e:
        raise bad(f"Telegram не принял токен: {e}")
    engine.recover("telegram")
    engine.wake()
    return connections()


@app.delete("/api/connections/{name}")
def disconnect(name: Literal["claude", "google", "email", "telegram"]):
    if name == "claude":
        ai.disconnect()
    elif name == "google":
        vault.delete("google_key")
        google_places.forget()
    elif name == "email":
        email.disconnect()
    else:
        telegram.disconnect()
    engine.recover({"claude": "ai"}.get(name, name))
    return connections()


# --- данные --------------------------------------------------------------------------------------------------------------
@app.get("/api/export.csv")
def export():
    out = io.StringIO()
    w = csv.writer(out, delimiter=";")
    w.writerow(["Компания", "Город", "Категория", "Сайт", "Состояние сайта", "Телефон", "Email", "Instagram", "Facebook", "Telegram", "Статус", "Интерес", "Оценка проекта", "Заметки"])
    # Название и телефон из Google Maps выгружать нельзя, поэтому таких строк здесь нет.
    safe = lambda v: "'" + v if isinstance(v, str) and v[:1] in "=+-@\t" and not v.startswith("+380") else v
    for r in db.all("SELECT * FROM leads WHERE name IS NOT NULL ORDER BY id"):
        w.writerow([safe(x if x is not None else "") for x in (
            r["name"], getattr(config.CITIES.get(r["city"]), "ru", ""), getattr(config.CATEGORIES.get(r["category"]), "ru", ""), r["website"],
            config.SITE_STATUSES.get(r["site_status"]), r["phone"], r["email"], r["instagram"], r["facebook"], r["telegram"],
            config.STATUSES.get(r["status"]), r["interest"], r["deal_value"] or r["estimated_value"], r["notes"])])
    return Response("\ufeff" + out.getvalue(), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": "attachment; filename=clients.csv"})


class Wipe(BaseModel):
    confirm: Literal["УДАЛИТЬ"]


@app.post("/api/wipe")
def wipe(body: Wipe):
    """Удаляет клиентов, переписку и статистику. Настройки, подключения и стоп-лист остаются."""
    engine.set_state(search="stopped", ai="stopped")
    with db.tx():
        for table in ("messages", "notifications", "events", "leads", "search_tasks", "seen_refs"):
            db.run(f"DELETE FROM {table}")
    db.run("VACUUM")
    shutil.rmtree(config.DATA / "places", ignore_errors=True)
    return {"ok": True}


# --- интерфейс ----------------------------------------------------------------------------------------------------------------
app.mount("/static", StaticFiles(directory=config.STATIC), name="static")


@app.get("/{path:path}")
def index(path: str):
    if path.startswith("api/"):
        raise bad("Не найдено", 404)
    return FileResponse(config.STATIC / "index.html")
