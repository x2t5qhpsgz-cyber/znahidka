import asyncio

import pytest

from app import manager, quality as q, settings

CTX = q.Context(kind="reply", names=q.tokens("Веб Майстерня Олена"), min_price=15000, max_price=120000)


def errors(text, ctx=CTX):
    r = q.review_local(text, ctx)
    return {(i.check, i.fragment) for i in r.issues if i.level == "error"}, r


@pytest.mark.parametrize("text", [
    "Дякую за відповідь! Розробка триватиме 7–14 днів, вартість від 15 000 до 30 000 грн.",
    "Так, звичайно. Можемо зателефонувати вам завтра після обіду, якщо вам зручно.",
    "Лендінг коштує від 15 до 30 тис. грн, точну суму назвемо після розмови.",
    "Якщо сайту ще немає, вже цього тижня можемо обговорити, які сторінки вам потрібні.",
    "Свято, цвях, бюджет, бюро, буряк, духмяний, рюкзак і п'ятниця написані правильно.",
])
def test_good_text_passes(text):
    found, r = errors(text)
    assert not found and r.ok


@pytest.mark.parametrize("text,check,fragment", [
    ("Мы робимо сайти.", "spelling", "Мы"),
    ("Вообще це важливо.", "spelling", "Вообще"),
    ("Наш компютер працює.", "spelling", "компютер"),
    ("Маємо звязок із клієнтами.", "spelling", "звязок"),
    ("Ми приймаємо участь у проєкті.", "naturalness", "приймаємо участь"),
    ("Буде скидка на роботу.", "naturalness", "скидка"),
    ("Сайт коштує 5000 грн.", "policy", "5000 грн"),
    ("Вартість від 200 000 грн.", "policy", "200 000 грн"),
    ("Вітаю, {імя}!", "policy", "{імя}"),
    ("Надішлю приклади завтра", "punctuation", "ішлю приклади завтра"),
    ("Дякую. надішлю приклади.", "punctuation", ". надішлю"),
])
def test_errors_block(text, check, fragment):
    found, r = errors(text)
    assert (check, fragment) in found and not r.ok


def test_tidy_fixes_mechanical_errors():
    r = q.review_local('Добрий день !  Ми робимо сайти,які працюють. Назва "Ромашка".', CTX)
    assert r.text == "Добрий день! Ми робимо сайти, які працюють. Назва «Ромашка»."
    assert r.ok and len(r.fixed) == 4


def test_latin_lookalikes_are_replaced():
    r = q.review_local("Допоможемо отримати бiльше клієнтів.", CTX)      # латинская i
    assert "більше" in r.text and r.fixed[0].fragment == "бiльше"


def test_first_message_needs_company_and_way_to_decline():
    ctx = q.Context(kind="first", company_name="Веб Майстерня")
    found, _ = errors("Добрий день! Пропонуємо створити сайт.", ctx)
    assert {c for c, _ in found} == {"policy"} and len(found) == 2


def test_default_templates_pass(profile, make_lead):
    for site in ("none", "social", "dead", "outdated"):
        lead = make_lead(site, website="https://salon.ua" if site in ("dead", "outdated") else None)
        for kind, t in (("first", profile.first_template), ("followup", profile.followup_template)):
            r = q.review_local(manager.fill(t, profile, lead), manager.quality_context(profile, lead, kind))
            assert r.ok, (site, kind, r.issues)


def test_every_site_fact_is_clean_ukrainian(profile, make_lead):
    from app import leads, site_audit
    for code in site_audit.FACTS:
        lead = make_lead("outdated", website="https://salon.ua")
        leads.update(lead["id"], site_findings=[site_audit.fact(code)])
        lead = leads.get(lead["id"])
        r = q.review_local(manager.fill(profile.first_template, profile, lead), manager.quality_context(profile, lead, "first"))
        assert r.ok, (code, r.issues)


def test_grammar_is_reported_as_unchecked_without_ai():
    assert q.review_local("Дякую за відповідь.", CTX).checks["grammar"] == "skipped"


def test_ai_editor_fixes_then_text_is_rechecked(claude):
    claude.add({"issues": [{"check": "grammar", "fragment": "дякую вас", "message": "падеж", "suggestion": "дякую вам"}], "corrected_text": "Дякую вам за відповідь.", "confirmed_words": []})
    r = asyncio.run(q.review("Дякую вас за відповідь.", CTX))
    assert r.ok and r.engine == "ai" and r.text == "Дякую вам за відповідь." and r.checks["grammar"] == "pass"


def test_ai_correction_that_breaks_a_rule_is_not_trusted(claude):
    bad = {"issues": [], "corrected_text": "Сайт коштує 5000 грн.", "confirmed_words": []}
    claude.add(bad), claude.add(bad)
    r = asyncio.run(q.review("Сайт коштує недорого.", CTX))
    assert not r.ok and r.checks["policy"] == "fail"


def test_user_text_is_reported_but_never_rewritten(claude):
    claude.add({"issues": [{"check": "logic", "fragment": "сайт", "message": "непонятно", "suggestion": ""}], "corrected_text": "Інший текст.", "confirmed_words": []})
    r = asyncio.run(q.review("Мій сайт.", CTX, rewrite=False))
    assert r.text == "Мій сайт." and not r.ok


def test_unknown_placeholder_rejected():
    with pytest.raises(ValueError):
        settings.save({"first_template": "Вітаю, {name}!"})


@pytest.mark.parametrize("text,cur,expected", [
    ("від 15 000 до 30 000 грн", "UAH", {15000, 30000}), ("15–30 тис. грн", "UAH", {15000, 30000}),
    ("25.000 грн", "UAH", {25000}), ("$500 або 700 доларів", "USD", {500, 700}), ("7–14 днів", "UAH", set()),
])
def test_prices(text, cur, expected):
    assert {v for v, _ in q.prices(text, cur)} == expected
