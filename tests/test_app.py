import asyncio
import json
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from app import auth, engine, leads, main, manager, quality, settings, site_audit, vault
from app.db import db
from app.sources import google_places, overture
from app.sources.base import Candidate, SourceError

H = {"x-app": "1"}
TEXT = "Добрий день! Це Олена, Веб Майстерня. Якщо тема неактуальна, просто дайте знати."


@pytest.fixture
def api():
    return TestClient(main.app, headers=H)      # без lifespan: фоновые задачи не запускаются


# --- нормализация и дубли -------------------------------------------------------------
@pytest.mark.parametrize("raw,out", [("067 123-45-67", "+380671234567"), ("+38 (067) 1234567", "+380671234567"), ("80671234567", "+380671234567"),
                                     ("+7 912 345 67 89", None), ("123", None), (None, None)])
def test_phone(raw, out):
    assert leads.norm_phone(raw) == out


@pytest.mark.parametrize("raw,net,out", [
    ("https://www.instagram.com/salon.lviv/?hl=uk", "instagram", "salon.lviv"), ("@salon", "instagram", "salon"), ("https://instagram.com/p/abc", "instagram", None),
    ("https://www.facebook.com/810186742520088", "facebook", "810186742520088"), ("https://facebook.com/profile.php?id=1000", "facebook", "1000"),
    ("https://www.facebook.com/people/Salon/61550000000000/", "facebook", "61550000000000"), ("https://t.me/salon_lviv", "telegram", "salon_lviv"),
    ("https://t.me/+380671234567", "telegram", None), ("javascript:alert(1)", "facebook", None)])
def test_handles(raw, net, out):
    assert leads.handle(raw, net) == out


@pytest.mark.parametrize("raw,out", [('"Салон краси "Врода""', "Салон краси «Врода»"), ('Салон "Маска"', "Салон «Маска»"), ("  Салон  краси ", "Салон краси"),
                                     ('"Мрія"', "Мрія"), ('Кафе "Липа', "Кафе Липа"), ("Beauty Room", "Beauty Room")])
def test_names_are_cleaned(raw, out):
    assert leads.clean_name(raw) == out


def test_blocked_mail_services_are_not_used():
    assert leads.norm_email("salon@mail.ru") is None and leads.norm_email("Salon@Gmail.com ") == "salon@gmail.com"


def test_fixed_site_is_not_criticised(profile, make_lead, monkeypatch):
    async def fixed(url, transport=None): return site_audit.Audit("ok", 95, [], url)
    monkeypatch.setattr(site_audit, "audit", fixed)
    lead = make_lead("dead", website="https://salon.ua")
    assert asyncio.run(manager.draft("first", lead)) is None and leads.get(lead["id"])["site_status"] == "ok"


def test_duplicates_and_stoplist(make_lead):
    a = make_lead(name="Салон «Мрія»", phone="0671112233")
    add = lambda **k: leads.add(Candidate("web", "z" + str(time.time()), city="lviv", category="beauty", **k), site_audit.Audit("none"))
    assert add(name="салон мрія") is None and add(name="Інша", phone="+380671112233") is None
    leads.delete(a["id"], forget=False)
    assert leads.get(a["id"]) is None and add(name="Нова", phone="0671112233") is None
    b = make_lead(name="Тиша", phone="0672223344")
    leads.delete(b["id"], forget=True)
    assert add(name="Тиша", phone="0672223344")


# --- анализ сайта ------------------------------------------------------------------------
def test_site_scoring():
    good = "<html><head><meta name=viewport content=x><meta name=description content=y></head><body><main>" + "Текст про салон. " * 30 + "© 2026</main></body></html>"
    old = "<html><body><center><font>" + "Старий сайт. " * 30 + "© 2015</font></center></body></html>"
    assert site_audit.analyze_html(good, "https://a.ua", 1, 1000, {}).status == "ok"
    r = site_audit.analyze_html(old, "http://a.ua", 1, 1000, {})
    assert r.status == "outdated" and {"no_https", "no_mobile", "legacy", "old_copyright"} <= {f["code"] for f in r.findings}


@pytest.mark.parametrize("url", ["http://127.0.0.1", "http://localhost", "http://169.254.169.254/", "http://[::1]/", "http://10.0.0.1"])
def test_internal_addresses_are_never_fetched(url):
    def explode(_): raise AssertionError("запрос ушёл во внутреннюю сеть")
    assert asyncio.run(site_audit.audit(url, httpx.MockTransport(explode))).status == "dead"


def test_redirect_to_internal_address_is_blocked(monkeypatch):
    async def public(host): return host == "salon.ua"
    monkeypatch.setattr(site_audit, "_public_host", public)
    t = httpx.MockTransport(lambda r: httpx.Response(302, headers={"location": "http://192.168.0.1/admin"}) if r.url.host == "salon.ua" else pytest.fail("внутренний адрес"))
    assert asyncio.run(site_audit.audit("https://salon.ua", t)).status == "dead"


def test_bot_protection_is_not_reported_as_dead(monkeypatch):
    async def public(host): return True
    monkeypatch.setattr(site_audit, "_public_host", public)
    t = httpx.MockTransport(lambda r: httpx.Response(404 if "robots" in r.url.path else 403))
    assert asyncio.run(site_audit.audit("https://salon.ua", t)).status == "unknown"


# --- поиск ------------------------------------------------------------------------------------
def fake_source(monkeypatch, items):
    monkeypatch.setattr(overture, "search", lambda city, cat, limit, offset=0: items[offset:offset + limit])


def cand(i, **k):
    return Candidate("open", f"r{i}", f"Барбершоп {i}", "lviv", "barber", phone=f"067100{i:04d}", **k)


def test_search_respects_daily_limit_and_resumes(profile, monkeypatch):
    settings.save({"leads_per_day": 5, "categories": ["barber"], "sources": ["open"]})
    engine.set_state(search="running")
    fake_source(monkeypatch, [cand(i) for i in range(30)])
    asyncio.run(engine.search_step())
    assert leads.found_today() == 5
    asyncio.run(engine.search_step())
    assert leads.found_today() == 5 and "выполнен" in engine.now_doing["search"]
    settings.save({"leads_per_day": 100})
    for _ in range(4):
        asyncio.run(engine.search_step())
    assert leads.found_today() == 30 and engine.next_task() is None


def test_paused_search_adds_nothing(profile, monkeypatch):
    settings.save({"categories": ["barber"], "sources": ["open"]})
    fake_source(monkeypatch, [cand(i) for i in range(12)])
    engine.set_state(search="paused")
    asyncio.run(engine.search_step())
    assert leads.found_today() == 0


def test_source_error_is_visible_and_does_not_stop_others(profile, monkeypatch):
    settings.save({"categories": ["barber"], "sources": ["open"]})
    engine.set_state(search="running")
    def boom(*a): raise SourceError("Нет связи")
    monkeypatch.setattr(overture, "search", boom)
    asyncio.run(engine.search_step())
    assert "Нет связи" in engine.errors["search"]["message"] and engine.next_task() is None


def test_own_domain_email_reveals_site(profile, monkeypatch):
    async def fake(url, transport=None): return site_audit.Audit("ok", 90, [], "https://" + url)
    monkeypatch.setattr(site_audit, "audit", fake)
    lid = asyncio.run(engine.evaluate(cand(1, email="info@barber.lviv.ua")))
    assert leads.get(lid)["site_status"] == "ok"
    assert leads.get(asyncio.run(engine.evaluate(cand(2, email="x@gmail.com"))))["site_status"] == "none"


def test_google_data_is_shown_but_not_stored(api, profile):
    place = {"id": "PLACE1", "displayName": {"text": "Салон Гугл"}, "internationalPhoneNumber": "+380 67 999 88 77", "formattedAddress": "вул. Тестова, 1", "googleMapsUri": "https://maps.google.com/?cid=1"}
    urls = []

    def server(r):
        urls.append(str(r.url).split("?")[0])
        assert r.headers["x-goog-api-key"] == "k" and r.headers["x-goog-fieldmask"]
        return httpx.Response(200, json=place if r.method == "GET" else {"places": [place]})
    google_places.transport = httpx.MockTransport(server)
    vault.put("google_key", "k")
    c = asyncio.run(google_places.search("lviv", "beauty", 20))[0]
    lid = asyncio.run(engine.evaluate(c))
    db.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    raw = (vault.config.DATA / "znahidka.db").read_bytes()
    assert "Салон Гугл".encode() not in raw and b"999 88 77" not in raw and b"380679998877" not in raw and b"PLACE1" in raw
    google_places._cache.clear()
    item = api.get("/api/leads").json()["items"][0]
    assert urls == ["https://places.googleapis.com/v1/places:searchText", "https://places.googleapis.com/v1/places/PLACE1"]
    assert item["name"] == "Салон Гугл" and item["links"]["viber"] and item["live"]
    assert "Салон Гугл" not in api.get("/api/export.csv").text


# --- режимы и расписание -----------------------------------------------------------------------------
def queued(lead, kind="first", channel="email"):
    r = quality.review_local(TEXT, manager.quality_context(settings.load(), lead, kind))
    mid = manager.save_message(lead, kind, channel, "Сайт", r, "ai")
    manager.approve(mid)
    return mid


def test_schedule_limits_and_gap(profile, make_lead, mailbox):
    a, b = queued(make_lead(email="a@s.ua")), queued(make_lead(email="b@s.ua"))
    assert engine.next_to_send() == a
    db.update("messages", a, status="sent", sent_at=time.time())
    assert engine.next_to_send() is None                             # пауза между первыми сообщениями
    db.update("messages", a, sent_at=time.time() - 3600)
    settings.save({"first_per_day": 1})
    if time.localtime().tm_hour >= 2:
        assert engine.next_to_send() is None                         # дневной потолок
    settings.save({"first_per_day": 5, "work_days": []})
    assert engine.next_to_send() is None                             # нерабочее время


@pytest.mark.parametrize("mode,kind,engine_name,status", [
    ("all", "reply", "ai", "pending"), ("first", "first", "ai", "pending"), ("first", "reply", "ai", "approved"), ("auto", "first", "ai", "approved"),
    ("auto", "first", "dictionary", "pending")])
def test_approval_modes(profile, make_lead, mailbox, mode, kind, engine_name, status):
    settings.save({"approval": mode})
    lead = make_lead(email="a@s.ua")
    r = quality.review_local(TEXT, manager.quality_context(settings.load(), lead, kind))
    r.engine = engine_name
    assert db.one("SELECT status FROM messages WHERE id=?", [manager.save_message(lead, kind, "email", "x", r, "ai")])["status"] == status


def test_unverified_company_is_held(profile, make_lead, mailbox):
    settings.save({"approval": "auto"})
    lead = make_lead(email="a@s.ua", verified=False)
    r = quality.review_local(TEXT, manager.quality_context(settings.load(), lead, "first"))
    r.engine = "ai"
    m = db.one("SELECT * FROM messages WHERE id=?", [manager.save_message(lead, "first", "email", "x", r, "ai")])
    assert m["status"] == "pending" and "нет сайта" in m["hold_reason"]


def test_followup_once_and_status_moves_to_waiting(profile, make_lead, mailbox):
    lead = make_lead(email="a@s.ua")
    leads.update(lead["id"], status="first_sent", first_sent_at=1, last_out_at=time.time() - 4 * 86400)
    assert engine.next_followup() == lead["id"]
    asyncio.run(engine.housekeeping())
    assert leads.get(lead["id"])["status"] == "waiting"
    asyncio.run(engine.draft_step())
    m = leads.messages(lead["id"])[-1]
    assert m["kind"] == "followup" and m["author"] == "template" and engine.next_followup() is None
    leads.update(lead["id"], followups=1)
    db.run("DELETE FROM messages")
    assert engine.next_followup() is None


def test_everything_is_off_on_first_launch():
    assert engine.state() == {"search": "stopped", "ai": "stopped"} and settings.load().approval == "all"


# --- API ----------------------------------------------------------------------------------------------------
def test_manual_flow_through_api(api, profile, make_lead):
    lead = make_lead()
    d = api.post(f"/api/leads/{lead['id']}/draft", json={}).json()
    m = d["messages"][0]
    assert m["status"] == "pending" and m["channel"] == "viber" and d["lead"]["links"]["viber"].startswith("viber://chat?number=%2B380")
    e = api.patch(f"/api/messages/{m['id']}", json={"body": "Мы робимо сайти."}).json()
    assert not e["quality"]["ok"]
    assert api.post(f"/api/messages/{m['id']}/approve").status_code == 400
    api.patch(f"/api/messages/{m['id']}", json={"body": TEXT})
    assert api.post(f"/api/messages/{m['id']}/approve").json()["status"] == "ready"
    assert api.post(f"/api/messages/{m['id']}/sent").json()["status"] == "sent"
    d = api.post(f"/api/leads/{lead['id']}/inbound", json={"body": "Цікаво", "channel": "viber"}).json()
    assert d["lead"]["status"] == "negotiating"
    dash = api.get("/api/dashboard?period=day").json()
    assert dash["totals"]["sent"] == 1 and dash["totals"]["reply"] == 1 and sum(dash["series"]["found"]) == 1 and dash["money"]["potential"] > 0
    api.patch(f"/api/leads/{lead['id']}", json={"status": "won", "deal_value": 40000})
    assert api.get("/api/dashboard").json()["money"]["won"] == 40000
    assert api.delete(f"/api/leads/{lead['id']}").status_code == 200
    assert db.scalar("SELECT count(*) FROM messages") == 0


def test_settings_persist_and_validate(api):
    assert api.put("/api/settings", json={"company_name": "Студія", "min_price": 20000}).status_code == 200
    db.close(); db.open()
    assert api.get("/api/settings").json()["company_name"] == "Студія"
    assert api.put("/api/settings", json={"max_price": 100}).status_code == 422
    assert api.put("/api/settings", json={"first_per_day": 500}).status_code == 422      # массовую рассылку включить нельзя
    assert api.put("/api/settings", json={"hack": 1}).status_code == 400


def test_ai_cannot_start_without_profile(api):
    assert api.post("/api/engine", json={"ai": "running"}).status_code == 400
    settings.save({"sender_name": "О", "company_name": "С", "services_description": "Д"})
    assert api.post("/api/engine", json={"ai": "running"}).json()["ai"] == "running"
    assert api.post("/api/engine", json={"ai": "stopped"}).json()["ai"] == "stopped"


def test_foreign_sites_are_rejected(api):
    raw = TestClient(main.app)
    assert raw.post("/api/engine", json={"search": "running"}).status_code == 403
    assert raw.post("/api/engine", json={}, headers={**H, "origin": "https://evil.com"}).status_code == 403
    assert raw.get("/api/leads", headers={"host": "evil.com"}).status_code == 403


def test_password_lock(api):
    assert api.post("/api/password", json={"new": "короткий"[:5]}).status_code == 400
    assert api.post("/api/password", json={"new": "надёжный-пароль"}).status_code == 200
    stranger = TestClient(main.app, headers=H)
    assert stranger.get("/api/leads").status_code == 401 and stranger.get("/api/session").json()["locked"]
    assert stranger.post("/api/login", json={"password": "нет"}).status_code == 401
    assert stranger.post("/api/login", json={"password": "надёжный-пароль"}).status_code == 200
    assert stranger.get("/api/leads").status_code == 200
    auth._fails.clear()


def test_responses_never_contain_secrets(api, mailbox):
    vault.put("anthropic_key", "sk-secret-123456")
    db.put("ai_mode", "key")
    text = api.get("/api/pulse").text + api.get("/api/bootstrap").text
    assert "sk-secret" not in text and "smtp.x" not in text


def test_wipe_needs_confirmation(api, make_lead):
    make_lead()
    assert api.post("/api/wipe", json={"confirm": "да"}).status_code == 422
    assert api.post("/api/wipe", json={"confirm": "УДАЛИТЬ"}).status_code == 200
    assert db.scalar("SELECT count(*) FROM leads") == 0


def test_csv_formula_injection(api, make_lead):
    make_lead(name="=HYPERLINK(1)")
    assert "'=HYPERLINK" in api.get("/api/export.csv").text


def test_codespaces_accepts_only_its_own_address(api, monkeypatch):
    monkeypatch.setenv("CODESPACES", "true")
    monkeypatch.setenv("CODESPACE_NAME", "happy-fox-123")
    mine = "happy-fox-123-8765.app.github.dev"
    post = lambda origin, host="localhost:8765": api.post("/api/engine", json={}, headers={"origin": origin, "host": host}).status_code
    assert post(f"https://{mine}") == 200 and post(f"https://{mine}", mine) == 200
    assert post("https://evil-8765.app.github.dev") == 403 and post(f"https://{mine}", "evil-8765.app.github.dev") == 403
    monkeypatch.delenv("CODESPACES")
    assert post(f"https://{mine}") == 403
