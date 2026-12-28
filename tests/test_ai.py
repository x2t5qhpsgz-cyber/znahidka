import asyncio

import pytest

from app import ai, engine, leads, manager, settings
from app.db import db
from app.sources import ai_search
from app.sources.base import SourceError

CHECK = {"operating": True, "website": None, "email": "salon@ukr.net", "phone": None, "instagram": "https://instagram.com/salon.lviv", "facebook": None, "telegram": None,
         "about": "Салон красоты", "needs": ["Онлайн-запись"], "service": "Лендінг"}


def reply(**kw):
    return {"intent": "price", "interest": 55, "should_reply": True, "text": "Лендінг коштує від 15 000 до 30 000 грн. Чи зручно вам поговорити телефоном?", "needs_human": False,
            "human_reason": "", "summary": "Спросил цену", "service": "Лендінг", **kw}


def proof(text):
    return {"issues": [], "corrected_text": text, "confirmed_words": []}


def test_request_shape(claude, profile):
    claude.add(proof("Так."))
    asyncio.run(ai.ask("t", "sys", "hi", ai.Proofread))
    r = claude.requests[0]
    b = r["body"]
    assert b["model"] == "claude-opus-5-6" and b["fallbacks"] == "default" and "server-side-fallback-2026-07-01" in r["headers"]["anthropic-beta"]
    assert b["output_config"]["effort"] == "medium" and b["output_config"]["format"]["type"] == "json_schema"
    assert b["output_config"]["format"]["schema"]["additionalProperties"] is False
    assert not {"temperature", "top_p", "top_k", "tool_choice", "thinking"} & set(b)
    assert r["headers"]["anthropic-version"] == "2026-10-21"


def test_haiku_has_no_fallbacks(claude, profile):
    settings.save({"ai_model": "claude-haiku-5-5"})
    claude.add(proof("Так."))
    asyncio.run(ai.ask("t", "s", "p", ai.Proofread))
    assert "fallbacks" not in claude.requests[0]["body"]


def test_cost_and_budget(claude, profile):
    claude.add(proof("Так."))
    asyncio.run(ai.ask("t", "s", "p", ai.Proofread))
    assert ai.spent_today() == pytest.approx(1000 * 4 / 1e6 + 100 * 20 / 1e6 + 0.02)
    settings.save({"ai_budget_usd": 0.1})
    db.run("UPDATE ai_usage SET cost=1")
    with pytest.raises(ai.AIError) as e:
        asyncio.run(ai.ask("t", "s", "p", ai.Proofread))
    assert e.value.kind == "budget" and len(claude.requests) == 1


def test_pause_turn_continues_with_same_content(claude, profile):
    claude.add(None, "pause_turn", [{"type": "server_tool_use", "id": "srvtoolu_1", "name": "web_search", "input": {"query": "x"}}])
    claude.add(proof("Так."))
    asyncio.run(ai.ask("t", "s", "p", ai.Proofread))
    assert [m["role"] for m in claude.requests[1]["body"]["messages"]] == ["user", "assistant"]


def test_broken_answer_is_discarded_and_retried(claude, profile):
    claude.add('{"issues": [', "schema_enforcement_failed"), claude.add(proof("Так."))
    out, _ = asyncio.run(ai.ask("t", "s", "p", ai.Proofread))
    assert out.corrected_text == "Так."


@pytest.mark.parametrize("status,text,kind", [(401, "bad key", "auth"), (400, "Your credit balance is too low", "credits"), (429, "slow", "limit"), (500, "oops", "api")])
def test_errors_are_explained(claude, profile, status, text, kind):
    claude.add(status, text)
    with pytest.raises(ai.AIError) as e:
        asyncio.run(ai.ask("t", "s", "p", ai.Proofread))
    assert e.value.kind == kind and ai.last_error["kind"] == kind


def test_search_drops_companies_without_a_real_page(claude, profile):
    results = [{"type": "web_search_tool_result", "tool_use_id": "srvtoolu_1", "content": [
        {"type": "web_search_result", "url": "https://www.olx.ua/d/uk/obyavlenie/manikyur-ID1.html", "title": "x", "encrypted_content": "e", "page_age": None}]}]
    empty = dict(website=None, phone=None, email=None, instagram=None, facebook=None, telegram=None, address=None, note="")
    claude.add({"companies": [{"name": "Манікюр Львів", "page_url": "https://olx.ua/d/uk/obyavlenie/manikyur-ID1.html", **empty},
                              {"name": "Вигадана", "page_url": "https://olx.ua/d/uk/obyavlenie/none.html", **empty}]}, content=results)
    found = asyncio.run(ai_search.search("olx", "lviv", "beauty", 10, []))
    assert [c.name for c in found] == ["Манікюр Львів"] and found[0].olx
    tool = claude.requests[0]["body"]["tools"][0]
    assert tool["type"] == "web_search_20260318" and tool["allowed_domains"] == ["olx.ua"] and tool["user_location"]["country"] == "UA"


def test_search_auth_error_is_permanent(claude, profile):
    claude.add(401, "bad")
    with pytest.raises(SourceError) as e:
        asyncio.run(ai_search.search("web", "lviv", "beauty", 10, []))
    assert e.value.permanent


def test_first_message_flow(claude, profile, make_lead):
    lead = make_lead(verified=False)
    body = ("Добрий день! Мене звати Олена, я представляю студію Веб Майстерня. Не вдалося знайти сайт вашого салону.\n\n"
            "Чи цікаво вам отримати коротку пропозицію? Якщо ні, просто дайте знати, і я більше не турбуватиму.")
    claude.add(CHECK), claude.add({"subject": "Сайт для салону", "body": body}), claude.add(proof(body))
    asyncio.run(engine.draft_step())
    m = leads.messages(lead["id"])[0]
    lead = leads.get(lead["id"])
    assert m["status"] == "pending" and m["author"] == "ai" and m["quality"]["ok"] and m["channel"] == "instagram"
    assert lead["verified"] and lead["instagram"] == "salon.lviv" and lead["email"] == "salon@ukr.net" and lead["analysis"]["needs"] == ["Онлайн-запись"]


def test_company_with_a_site_is_not_contacted(claude, profile, make_lead, monkeypatch):
    from app import site_audit

    async def fake(url, transport=None):
        return site_audit.Audit("ok", 95, [], url)
    monkeypatch.setattr(site_audit, "audit", fake)
    lead = make_lead(verified=False)
    claude.add({**CHECK, "website": "https://salon.lviv.ua"})
    asyncio.run(engine.draft_step())
    assert leads.get(lead["id"])["site_status"] == "ok" and not leads.messages(lead["id"])


def test_reply_flow_marks_interest(claude, profile, make_lead):
    lead = make_lead()
    asyncio.run(manager.receive(lead["id"], "viber", "Добрий день, цікаво. Скільки коштує?"))
    r = reply(intent="interested", interest=80)
    claude.add(r), claude.add(proof(r["text"]))
    asyncio.run(engine.draft_step())
    lead = leads.get(lead["id"])
    assert lead["status"] == "interested" and lead["interest"] == 80
    assert leads.messages(lead["id"])[-1]["status"] == "pending"
    assert db.scalar("SELECT count(*) FROM notifications WHERE kind='interested'") == 1
    assert engine.next_reply() is None
    prompt = claude.requests[0]["body"]["messages"][0]["content"]
    assert "Скільки коштує?" in prompt.split("<client_message>")[1]


def test_refusal_ends_conversation_silently(claude, profile, make_lead):
    lead = make_lead()
    asyncio.run(manager.receive(lead["id"], "viber", "Дякую, у нас вже є розробник."))
    claude.add(reply(intent="refusal", interest=5))
    asyncio.run(engine.draft_step())
    assert leads.get(lead["id"])["status"] == "declined"
    assert [m["direction"] for m in leads.messages(lead["id"])] == ["in"]


def test_handoff_waits_for_owner_even_on_autopilot(claude, profile, make_lead):
    settings.save({"approval": "auto"})
    lead = make_lead()
    asyncio.run(manager.receive(lead["id"], "viber", "Згоден, готуйте договір"))
    r = reply(intent="agreed", interest=95, needs_human=True, human_reason="Клиент просит договор", text="Дякую! Передам ваше прохання керівнику.")
    claude.add(r), claude.add(proof(r["text"]))
    asyncio.run(engine.draft_step())
    m = leads.messages(lead["id"])[-1]
    assert m["status"] == "pending" and m["hold_reason"] == "Клиент просит договор"
    assert leads.get(lead["id"])["needs_human"]


def test_persona_never_pretends_to_be_human(profile):
    p = manager.persona(profile)
    assert "Never claim or imply that you are a human" in p and "Only Ukrainian" in p and "120000 UAH" in p


def test_failed_reply_goes_to_human_once(claude, profile, make_lead):
    lead = make_lead()
    asyncio.run(manager.receive(lead["id"], "viber", "Питання"))
    claude.add(None, "refusal")
    with pytest.raises(ai.AIError):
        asyncio.run(engine.draft_step())
    assert leads.get(lead["id"])["needs_human"] and engine.next_reply() is None


def test_search_cannot_eat_the_budget_for_replies(profile):
    db.put("ai_mode", "key")
    settings.save({"sources": ["open", "web"], "categories": ["barber"], "ai_budget_usd": 1})
    assert engine.next_task()[0] == "open"                       # бесплатный источник идёт первым
    settings.save({"sources": ["web"]})
    assert engine.next_task()[0] == "web"
    db.insert("ai_usage", ts=__import__("time").time(), purpose="search", model="m", input=0, output=0, cache_read=0, cache_write=0, searches=0, cost=0.5)
    assert engine.next_task() is None and ai.spent_today() < 1
