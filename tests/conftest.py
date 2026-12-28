import json
import time

import anthropic
import httpx2
import pytest

from app import ai, config, engine, leads, settings, site_audit
from app.channels import telegram
from app.db import db
from app.sources import google_places
from app.sources.base import Candidate


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch):
    db.close()
    monkeypatch.setattr(config, "DATA", tmp_path / "data")
    db.open()
    ai._client = None
    ai.last_error = None
    google_places._cache.clear()
    engine.errors.clear()
    engine.blocked.clear()
    yield
    google_places.transport = telegram.transport = None
    db.close()


@pytest.fixture
def profile():
    return settings.save({
        "sender_name": "Олена", "company_name": "Веб Майстерня", "company_contacts": "+380 67 123 45 67",
        "services_description": "Створюємо сайти для малого бізнесу.", "cities": ["lviv"], "categories": ["beauty", "barber"],
        "work_days": [0, 1, 2, 3, 4, 5, 6], "work_from": "00:00", "work_to": "23:59",
    })


@pytest.fixture
def make_lead():
    n = 0

    def make(status="none", **kw):
        nonlocal n
        n += 1
        data = dict(source="open", ref=f"ref{n}", name=f"Салон {n}", city="lviv", category="beauty", phone=f"+38067000{n:04d}")
        verified = kw.pop("verified", True)
        data.update(kw)
        lead_id = leads.add(Candidate(**data), site_audit.Audit(status), verified=verified)
        return leads.get(lead_id)

    return make


@pytest.fixture
def mailbox():
    from app import vault
    vault.put("email_password", "x")
    db.put("email", {"address": "me@studio.ua", "smtp_host": "smtp.x", "smtp_port": 465, "imap_host": "imap.x", "imap_port": 993})


class FakeClaude:
    """Подменяет сеть, а не SDK: проверяем настоящий HTTP-запрос."""

    def __init__(self):
        self.requests, self.answers = [], []

    def add(self, payload, stop="end_turn", content=None):
        self.answers.append((payload, stop, content))

    def handler(self, request):
        body = json.loads(request.content)
        self.requests.append({"url": str(request.url), "headers": request.headers, "body": body})
        payload, stop, content = self.answers.pop(0)
        if isinstance(payload, int):
            return httpx2.Response(payload, json={"type": "error", "error": {"type": "x", "message": stop}})
        blocks = (content or []) + ([{"type": "text", "text": payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)}] if payload is not None else [])
        return httpx2.Response(200, json={"id": "msg_1", "type": "message", "role": "assistant", "model": body["model"], "content": blocks, "stop_reason": stop,
                                          "stop_sequence": None, "usage": {"input_tokens": 1000, "output_tokens": 100, "server_tool_use": {"web_search_requests": 2, "web_fetch_requests": 0}}})


@pytest.fixture
def claude(monkeypatch):
    fake = FakeClaude()
    client = anthropic.AsyncAnthropic(api_key="test", max_retries=0,
                                      http_client=anthropic.DefaultAsyncHttpxClient(transport=httpx2.MockTransport(fake.handler)))
    db.put("ai_mode", "key")
    monkeypatch.setattr(ai, "client", lambda: client)
    return fake


@pytest.fixture
def now():
    return time.time()
