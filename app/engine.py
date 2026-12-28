"""Фоновая работа: поиск, подготовка сообщений, отправка, чтение ответов.

Два независимых выключателя: поиск и AI-менеджер. Оба изначально выключены.
Черновики готовятся в любое время, отправка идёт только в рабочие часы.
"""
from __future__ import annotations

import asyncio
import logging
import random
import time

from . import ai, channels, config, leads, manager, settings as settings_mod, site_audit
from .channels import email, telegram
from .db import db, event, notify
from .site_audit import Audit
from .sources import ai_search, google_places, overture
from .sources.base import Candidate, SourceError

log = logging.getLogger("engine")

BATCH = 12
REPEAT = {"open": 30 * 86400, "google": 30 * 86400}     # как часто возвращаться к исчерпанной паре город+категория
REPEAT_AI = 7 * 86400

now_doing: dict[str, str] = {"search": "", "ai": ""}
errors: dict[str, dict] = {}                               # что сейчас мешает: показываем в интерфейсе
blocked: dict[str, float] = {}                             # источник -> до какого времени не трогать
_tasks: list[asyncio.Task] = []
_wake = asyncio.Event()
_loop: asyncio.AbstractEventLoop | None = None


def wake() -> None:
    """Будит фоновые циклы. Можно вызывать из любого потока."""
    if _loop and not _loop.is_closed():
        _loop.call_soon_threadsafe(_wake.set)


# --- выключатели -----------------------------------------------------------------------
def state() -> dict:
    return {"search": "stopped", "ai": "stopped", **db.get("engine", {})}


def set_state(**patch: str) -> dict:
    new = {**state(), **patch}
    db.put("engine", new)
    event("engine", **new)
    if patch.get("search") == "running":
        blocked.clear()
        errors.pop("search", None)
    for k in ("search", "ai"):
        if new[k] != "running":
            now_doing[k] = ""
    wake()
    return new


def running(what: str) -> bool:
    return state()[what] == "running"


def fail(where: str, message: str) -> None:
    errors[where] = {"message": message, "ts": time.time()}
    db.rev += 1


def recover(where: str) -> None:
    if errors.pop(where, None):
        db.rev += 1


def doing(what: str, text: str) -> None:
    if now_doing[what] != text:
        now_doing[what] = text
        db.rev += 1


# --- поиск ----------------------------------------------------------------------------------
def source_ready(source: str) -> bool:
    if source == "open":
        return True
    if source == "google":
        return google_places.available()
    return ai_search.available()


def next_task() -> tuple[str, str, str] | None:
    """Самая давно не проверявшаяся тройка источник + город + категория."""
    s, now = settings_mod.load(), time.time()
    ai_ok = ai.search_allowed()
    known = {(r["source"], r["city"], r["category"]): r for r in db.all("SELECT * FROM search_tasks")}
    options = []
    for source in s.sources:
        paid = source not in ("open", "google")
        if not source_ready(source) or blocked.get(source, 0) > now or (paid and not ai_ok):
            continue
        for city in s.cities:
            for cat in s.categories:
                row = known.get((source, city, cat))
                if row and row["exhausted_at"] and row["exhausted_at"] > now - REPEAT.get(source, REPEAT_AI):
                    continue
                # Бесплатные источники обходим первыми, платный веб-поиск добирает остаток плана.
                options.append((((row or {}).get("last_run") or 0) + (3600 if paid else 0), random.random(), (source, city, cat)))
    return min(options)[2] if options else None


async def fetch(source: str, city: str, category: str) -> tuple[list[Candidate], bool]:
    """Порция кандидатов и признак, что источник по этой паре исчерпан."""
    row = db.one("SELECT * FROM search_tasks WHERE source=? AND city=? AND category=?", [source, city, category]) or {}
    if source == "open":
        offset = 0 if row.get("exhausted_at") else row.get("seen", 0)
        got = await asyncio.to_thread(overture.search, city, category, BATCH, offset)
        return got, len(got) < BATCH
    if source == "google":
        return await google_places.search(city, category, 60), True
    skip = [r["name"] for r in db.all("SELECT name FROM leads WHERE city=? AND category=? AND name IS NOT NULL ORDER BY id DESC LIMIT 40", [city, category])]
    return await ai_search.search(source, city, category, 10, skip), True


async def evaluate(c: Candidate) -> int | None:
    """Проверяет сайт компании и, если она подходит, добавляет в CRM."""
    if db.scalar("SELECT 1 FROM seen_refs WHERE source=? AND ref=?", [c.source, c.ref]):
        return None
    db.run("INSERT OR IGNORE INTO seen_refs(source,ref,ts) VALUES(?,?,?)", [c.source, c.ref, time.time()])
    if settings_mod.load().require_contact and not leads.reachable(c):
        return None
    if leads.duplicate(c):
        return None
    if c.website:
        audit = await site_audit.audit(c.website)
    else:
        audit = Audit("none")
        domain = site_audit.domain_from_email(c.email)
        if domain:                                      # почта на своём домене: проверим, нет ли там сайта
            probe = await site_audit.audit(domain)
            if probe.status in ("ok", "outdated"):
                audit = probe
    return leads.add(c, audit)


async def search_step() -> float:
    """Один шаг поиска. Возвращает паузу до следующего."""
    s = settings_mod.load()
    if leads.found_today() >= s.leads_per_day:
        doing("search", "План на сегодня выполнен")
        return 60
    task = next_task()
    if not task:
        doing("search", "Все выбранные города и категории просмотрены" if s.cities and s.categories else "Выберите города и категории")
        return 60
    source, city, cat = task
    doing("search", f"{config.CITIES[city].ru} · {config.CATEGORIES[cat].ru} · {config.SOURCES[source]}")
    row = [source, city, cat]
    db.run("INSERT INTO search_tasks(source,city,category,last_run) VALUES(?,?,?,?) "
           "ON CONFLICT(source,city,category) DO UPDATE SET last_run=excluded.last_run", [*row, time.time()])
    try:
        found, exhausted = await fetch(source, city, cat)
    except SourceError as e:
        blocked[source] = time.time() + (3600 if e.permanent else 300)
        db.run("UPDATE search_tasks SET error=? WHERE source=? AND city=? AND category=?", [e.message, *row])
        fail("search", f"{config.SOURCES[source]}: {e.message}")
        return 5
    recover("search")
    added = done = 0
    gate = asyncio.Semaphore(4)

    async def one(c: Candidate) -> None:
        nonlocal added, done
        async with gate:
            if not running("search") or leads.found_today() >= s.leads_per_day:
                return
            done += 1
            try:
                added += bool(await evaluate(c))
            except Exception:
                log.exception("не удалось проверить компанию из источника %s", source)

    await asyncio.gather(*(one(c) for c in found))
    complete = done == len(found)
    db.run("UPDATE search_tasks SET seen=seen+?, found=found+?, error=NULL, exhausted_at=? WHERE source=? AND city=? AND category=?",
           [done, added, time.time() if exhausted and complete else None, *row])
    return 4 if source == "open" else 15


# --- AI-менеджер: черновики --------------------------------------------------------------------------
def first_drafts_today() -> int:
    return db.scalar("SELECT count(*) FROM messages WHERE kind='first' AND direction='out' AND status<>'rejected' AND created_at>=?", [ai.day_start()]) or 0


NO_DRAFT = "NOT EXISTS (SELECT 1 FROM messages m WHERE m.lead_id=l.id AND m.direction='out' AND m.status IN ('pending','approved','ready','sending','failed'))"


def next_reply() -> int | None:
    return db.scalar(f"""SELECT l.id FROM leads l JOIN messages i ON i.lead_id=l.id AND i.direction='in'
        WHERE l.ai_paused=0 AND l.status NOT IN ('declined','won') AND {NO_DRAFT}
        GROUP BY l.id HAVING max(i.created_at) > COALESCE(json_extract(l.analysis,'$.answered'),0)
          AND max(i.created_at) > COALESCE(l.last_out_at,0) ORDER BY max(i.created_at) LIMIT 1""")


def next_followup() -> int | None:
    s = settings_mod.load()
    return db.scalar(f"""SELECT l.id FROM leads l WHERE l.ai_paused=0 AND l.status IN ('first_sent','waiting') AND l.last_in_at IS NULL
        AND l.followups < ? AND l.last_out_at < ? AND l.outreach_error IS NULL AND {NO_DRAFT}
        AND NOT EXISTS (SELECT 1 FROM messages r WHERE r.lead_id=l.id AND r.kind='followup' AND r.status='rejected' AND r.author<>'client' AND r.created_at > l.last_out_at)
        ORDER BY l.last_out_at LIMIT 1""", [s.max_followups, time.time() - s.followup_days * 86400])


def next_first() -> int | None:
    marks = ",".join("?" * len(config.SITE_LEAD))
    rows = db.all(f"""SELECT l.* FROM leads l WHERE l.ai_paused=0 AND l.status='new' AND l.first_sent_at IS NULL AND l.outreach_error IS NULL
        AND l.site_status IN ({marks}) AND NOT EXISTS (SELECT 1 FROM messages m WHERE m.lead_id=l.id)
        ORDER BY (l.email IS NOT NULL) DESC, l.site_status IN ('dead','outdated') DESC, l.id LIMIT 1""", config.SITE_LEAD)
    return rows[0]["id"] if rows else None


async def draft_step() -> float:
    s = settings_mod.load()
    if s.missing():
        doing("ai", "Заполните профиль в настройках")
        return 20
    lead_id = next_reply() if ai.available() else None
    if lead_id:
        doing("ai", "Готовит ответ клиенту")
        try:
            await manager.answer(lead_id)
        except ai.AIError as e:
            if e.kind in ("refusal", "format"):          # повтор не поможет: отдаём человеку
                lead = leads.get(lead_id)
                reason = "AI не смог подготовить ответ, ответьте сами"
                leads.update(lead_id, needs_human=reason, analysis={**lead["analysis"], "answered": time.time()})
                await manager.alert("human", f"{lead['name'] or 'Клиент'}: нужно ваше участие", reason, lead_id)
            raise
        return 2
    lead_id = next_followup()
    if lead_id:
        doing("ai", "Готовит напоминание")
        await manager.draft("followup", await manager.live(lead_id))
        return 2
    if first_drafts_today() < s.first_per_day:
        lead_id = next_first()
        if lead_id:
            lead = await manager.live(lead_id)
            if ai.available() and not lead["analysis"].get("needs") and lead["name"]:
                doing("ai", "Изучает компанию")
                lead = await manager.research(lead)
                if lead["site_status"] not in config.SITE_LEAD or lead["outreach_error"]:
                    return 1                             # сайт нашёлся: писать незачем
            doing("ai", "Пишет первое сообщение")
            await manager.draft("first", lead)
            return 2
    waiting = db.scalar("SELECT count(*) FROM messages WHERE status IN ('pending','ready')")
    doing("ai", "Ждёт вашего одобрения" if waiting else "Ждёт ответов и новых компаний")
    return 10


# --- отправка ---------------------------------------------------------------------------------------------
def next_to_send() -> int | None:
    s = settings_mod.load()
    if not s.working_now():
        return None
    reply = db.scalar("SELECT id FROM messages WHERE status='approved' AND kind IN ('reply','manual') ORDER BY approved_at LIMIT 1")
    if reply:
        return reply
    last = db.scalar("SELECT max(sent_at) FROM messages WHERE kind IN ('first','followup') AND status='sent'") or 0
    if time.time() - last < s.min_gap_minutes * 60:
        return None
    allow_first = leads.first_sent_today() < s.first_per_day
    return db.scalar("SELECT id FROM messages WHERE status='approved' AND (kind='followup' OR (kind='first' AND ?)) ORDER BY approved_at LIMIT 1", [allow_first])


async def send_step() -> float:
    mid = next_to_send()
    if not mid:
        return 10
    try:
        await channels.deliver(mid)
        recover("send")
    except channels.SendError as e:
        fail("send", str(e))
        m = db.one("SELECT lead_id FROM messages WHERE id=?", [mid])
        notify("error", "Сообщение не отправлено", str(e), m["lead_id"] if m else None)
    return 3


# --- входящие --------------------------------------------------------------------------------------------------
async def email_step() -> float:
    if not db.get("email"):
        return 15
    try:
        for lead_id, body, ext, ts in await email.poll():
            await manager.receive(lead_id, "email", body, ext, ts)
        recover("email")
    except email.EmailError as e:
        fail("email", str(e))
        return 180
    return 60


async def telegram_step() -> float:
    if not db.get("telegram"):
        return 10
    try:
        for lead_id, body, ext, ts in await telegram.poll():
            await manager.receive(lead_id, "telegram", body, ext, ts)
        recover("telegram")
    except telegram.TelegramError as e:
        fail("telegram", str(e))
        return 30
    return 0.5


async def housekeeping() -> float:
    now = time.time()
    for r in db.all("SELECT id FROM leads WHERE status='first_sent' AND last_out_at<?", [now - 86400]):
        leads.set_status(r["id"], "waiting")
    db.run("DELETE FROM sessions WHERE expires<?", [now])
    return 300


# --- запуск ---------------------------------------------------------------------------------------------------------
async def loop(name: str, step, switch: str | None = None) -> None:
    """Повторяет шаг. Ошибка одного шага не останавливает приложение."""
    while True:
        pause = 3.0
        if switch is None or running(switch):
            try:
                pause = await step()
            except ai.AIError as e:
                fail("ai", e.message)
                pause = {"budget": 600, "credits": 600, "auth": 120, "off": 60, "limit": 60, "network": 30}.get(e.kind, 20)
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("шаг %s", name)
                fail(name, "Внутренняя ошибка, подробности в журнале data/app.log")
                pause = 30
            else:
                if name == "drafts" and ai.last_error is None:
                    recover("ai")
        try:
            await asyncio.wait_for(_wake.wait(), timeout=max(pause, 0.2))
            await asyncio.sleep(0.05)
            _wake.clear()
        except asyncio.TimeoutError:
            pass


def start() -> None:
    global _loop
    _loop = asyncio.get_running_loop()
    # Отправка, прерванная выключением: неизвестно, ушло ли сообщение. Решает человек.
    db.run("UPDATE messages SET status='failed', error='Приложение закрылось во время отправки. Проверьте, дошло ли сообщение' WHERE status='sending'")
    for name, step, switch in [("search", search_step, "search"), ("drafts", draft_step, "ai"), ("send", send_step, "ai"),
                               ("email", email_step, None), ("telegram", telegram_step, None), ("housekeeping", housekeeping, None)]:
        _tasks.append(asyncio.create_task(loop(name, step, switch), name=name))


async def stop() -> None:
    for t in _tasks:
        t.cancel()
    await asyncio.gather(*_tasks, return_exceptions=True)
    _tasks.clear()
