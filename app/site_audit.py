"""Анализ сайта: открывается ли, адаптирован ли под телефон, насколько устарел.

Загружается одна главная страница, как это сделал бы браузер, с честным User-Agent
и с уважением к robots.txt. Внутренние адреса сети недоступны.
"""
from __future__ import annotations

import asyncio
import ipaddress
import re
import socket
import time
from dataclasses import dataclass, field
from datetime import datetime
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import httpx
from bs4 import BeautifulSoup

from . import config

MAX_BYTES = 3_000_000
SOCIAL = ("facebook.com", "fb.com", "instagram.com", "t.me", "tiktok.com", "youtube.com", "linktr.ee", "taplink.cc",
          "taplink.ws", "twitter.com", "x.com", "viber.com", "wa.me", "vk.com", "linkedin.com", "threads.net",
          "business.site", "google.com", "goo.gl", "g.page", "maps.app.goo.gl", "olx.ua", "booking.com", "glovoapp.com",
          "bolt.eu", "tripadvisor.com", "foursquare.com", "ok.ru", "beauty-pro.com", "easyweek.io", "yclients.com",
          "booksy.com", "alteg.io", "altegio.com", "n1.beauty", "zapys.com", "cleverbox-crm.com", "wlaunch.net", "doc.ua", "helsi.me",
          "likarni.com", "top20.ua", "rest.ua", "zoon.com.ua", "list.in.ua", "choiceqr.com", "2gis.ua", "mister.am", "expz.menu", "menu.ps.me")
PUBLIC_MAIL = {"gmail.com", "ukr.net", "i.ua", "meta.ua", "outlook.com", "hotmail.com", "yahoo.com", "icloud.com", "bigmir.net",
               "mail.ru", "bk.ru", "list.ru", "inbox.ru", "yandex.ru", "yandex.ua", "rambler.ru", "ya.ru", "live.com", "me.com",
               "email.ua", "online.ua", "proton.me", "protonmail.com", "aol.com", "yandex.com", "googlemail.com", "ua.fm", "3g.ua"}
EMAIL = re.compile(r"[a-z0-9][a-z0-9._%+-]*@[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,10}", re.I)


@dataclass
class Audit:
    status: str                                   # ok | outdated | dead | social | none | unknown
    score: int | None = None                      # 100 — современный сайт
    findings: list[dict] = field(default_factory=list)   # {code, ru, uk}
    url: str | None = None
    contacts: dict = field(default_factory=dict)


# Факт для владельца по-русски и для письма клиенту по-украински.
FACTS = {
    "no_mobile": (35, "Не адаптирован под телефон", "він не адаптований для телефонів"),
    "no_https": (25, "Нет защищённого соединения (HTTPS)", "він працює без захищеного з'єднання"),
    "bad_cert": (25, "Ошибка сертификата безопасности", "браузер попереджає про проблему з безпекою"),
    "old_copyright": (15, "На сайте указан старый год", "інформація на ньому давно не оновлювалася"),
    "legacy": (25, "Устаревшая вёрстка (фреймы, Flash, таблицы)", "він зроблений за застарілою технологією"),
    "slow": (12, "Долго отвечает", "він довго завантажується"),
    "heavy": (8, "Тяжёлая главная страница", "головна сторінка завантажується важко"),
    "no_meta": (8, "Нет описания для поисковиков", "пошукові системи не бачать його опису"),
    "old_tech": (15, "Старая версия движка", "він працює на застарілій версії системи"),
    "empty": (40, "Почти пустая страница", "на ньому майже немає інформації"),
}


def host_of(url: str) -> str:
    return (urlsplit(url if "//" in url else "//" + url).hostname or "").lower().removeprefix("www.")


def is_social(url: str) -> bool:
    h = host_of(url)
    return any(h == s or h.endswith("." + s) for s in SOCIAL)


def normalize_url(url: str) -> str:
    url = url.strip()
    return url if re.match(r"https?://", url, re.I) else "https://" + url


def domain_from_email(email: str | None) -> str | None:
    """info@salon.ua подсказывает, что у компании может быть сайт salon.ua."""
    if not email or "@" not in email:
        return None
    d = email.rsplit("@", 1)[1].lower().strip()
    return None if d in PUBLIC_MAIL else d


async def _public_host(host: str) -> bool:
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError):
        return False
    return bool(infos) and all(ipaddress.ip_address(i[4][0].split("%")[0]).is_global for i in infos)


class Blocked(Exception):
    pass


async def _get(client: httpx.AsyncClient, url: str, limit: int = MAX_BYTES) -> tuple[httpx.Response, bytes, float]:
    """GET с ручными переходами: каждый адрес в цепочке проверяется заново."""
    started = time.monotonic()
    for _ in range(6):
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.hostname or not await _public_host(parts.hostname):
            raise Blocked(url)
        async with client.stream("GET", url) as r:
            if r.is_redirect and r.headers.get("location"):
                url = urljoin(url, r.headers["location"])
                continue
            body = b""
            async for chunk in r.aiter_bytes():
                body += chunk
                if len(body) > limit:
                    break
            return r, body, time.monotonic() - started
    raise httpx.TooManyRedirects("too many redirects")


async def _allowed(client: httpx.AsyncClient, url: str) -> bool:
    try:
        r, body, _ = await _get(client, urljoin(url, "/robots.txt"), 200_000)
    except Exception:
        return True
    if r.status_code != 200 or "html" in r.headers.get("content-type", ""):
        return True
    rp = RobotFileParser()
    rp.parse(body.decode("utf-8", "replace").splitlines())
    return rp.can_fetch("ZnahidkaBot", url)


def analyze_html(html: str, url: str, elapsed: float, size: int, headers: dict) -> Audit:
    """Чистая функция: оценка по содержимому страницы."""
    soup = BeautifulSoup(html, "html.parser")
    codes: list[str] = []
    if urlsplit(url).scheme != "https":
        codes.append("no_https")
    if not soup.find("meta", attrs={"name": re.compile("^viewport$", re.I)}):
        codes.append("no_mobile")
    if soup.find(["frameset", "marquee", "font", "center"]) or re.search(r"\.swf\b|x-shockwave-flash", html, re.I) \
            or len(soup.find_all("table")) >= 6 and not soup.find(["header", "nav", "section", "main"]):
        codes.append("legacy")
    text = soup.get_text(" ", strip=True)
    years = [int(y) for y in re.findall(r"(?:©|&copy;|copyright|\(c\))[^0-9]{0,40}(?:20\d\d\s*[-–—]\s*)?(20\d\d)", html + " " + text, re.I)]
    if years and max(years) <= datetime.now().year - 4:
        codes.append("old_copyright")
    gen = soup.find("meta", attrs={"name": re.compile("^generator$", re.I)})
    generator = (gen.get("content") or "") if gen else ""
    m = re.search(r"(WordPress|Joomla!?|Drupal)\D{0,5}(\d+)", generator, re.I)
    if m and int(m.group(2)) < {"w": 6, "j": 4, "d": 10}[m.group(1)[0].lower()]:
        codes.append("old_tech")
    elif re.search(r"PHP/5\.", headers.get("x-powered-by", "")):
        codes.append("old_tech")
    if not soup.find("meta", attrs={"name": re.compile("^description$", re.I)}):
        codes.append("no_meta")
    if elapsed > 6:
        codes.append("slow")
    if size >= MAX_BYTES:
        codes.append("heavy")
    # Одностраничные приложения отдают пустой HTML: это не признак плохого сайта.
    is_spa = bool(soup.find(id=re.compile("^(root|app|__next|__nuxt)$"))) or len(soup.find_all("script", src=True)) > 3
    if len(text) < 150 and not is_spa:
        codes.append("empty")

    score = max(0, 100 - sum(FACTS[c][0] for c in codes))
    contacts = extract_contacts(soup, html)
    return Audit("ok" if score > 60 else "outdated", score, [fact(c) for c in codes], url, contacts)


def fact(code: str) -> dict:
    _, ru, uk = FACTS[code]
    return {"code": code, "ru": ru, "uk": uk}


def extract_contacts(soup: BeautifulSoup, html: str) -> dict:
    out: dict[str, str] = {}
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        low = href.lower()
        if low.startswith("mailto:") and "email" not in out:
            m = EMAIL.search(href)
            if m:
                out["email"] = m.group(0).lower()
        elif low.startswith("tel:") and "phone" not in out:
            out["phone"] = href[4:]
        elif "instagram.com/" in low and "/p/" not in low and "instagram" not in out:
            out["instagram"] = href
        elif "facebook.com/" in low and "sharer" not in low and "facebook" not in out:
            out["facebook"] = href
        elif re.search(r"//(t\.me|telegram\.me)/(?!share)", low) and "telegram" not in out:
            out["telegram"] = href
    if "email" not in out:
        m = EMAIL.search(soup.get_text(" "))
        if m and not m.group(0).lower().endswith((".png", ".jpg", ".webp")):
            out["email"] = m.group(0).lower()
    return out


async def audit(url: str, transport: httpx.AsyncBaseTransport | None = None) -> Audit:
    if not url:
        return Audit("none")
    if is_social(url):
        return Audit("social", url=url)
    target = normalize_url(url)
    headers = {"User-Agent": config.USER_AGENT, "Accept": "text/html,*/*;q=0.8", "Accept-Language": "uk,en;q=0.5"}
    timeout = httpx.Timeout(12, connect=7)
    async with httpx.AsyncClient(headers=headers, timeout=timeout, transport=transport) as client:
        problems: list[str] = []
        candidates = [target] if target.startswith("http://") else [target, "http://" + target.split("//", 1)[1]]
        for i, candidate in enumerate(candidates):
            try:
                if i == 0 and not await _allowed(client, candidate):
                    return Audit("unknown", url=target)
                r, body, elapsed = await _get(client, candidate)
            except Blocked:
                return Audit("dead", 0, [{"code": "dns", "ru": "Домен не существует", "uk": "він не відкривається"}], target)
            except httpx.ConnectError as e:
                if "CERTIFICATE" in str(e).upper():
                    problems.append("bad_cert")
                continue
            except (httpx.HTTPError, httpx.InvalidURL):
                continue
            if r.status_code in (401, 403, 405, 406, 429, 451) or r.status_code == 503:
                return Audit("unknown", url=target)     # защита от роботов: выводов не делаем
            if r.status_code >= 400:
                continue
            if "html" not in r.headers.get("content-type", "html"):
                return Audit("unknown", url=target)
            final = str(r.url)
            if is_social(final):
                return Audit("social", url=final)
            result = analyze_html(body.decode(r.encoding or "utf-8", "replace"), final, elapsed, len(body), dict(r.headers))
            if "bad_cert" in problems:
                result.findings = [fact("bad_cert")] + [f for f in result.findings if f["code"] != "no_https"]
                result.score = max(0, (result.score or 0) - (0 if any(f["code"] == "no_https" for f in result.findings) else FACTS["bad_cert"][0]))
                result.status = "ok" if result.score > 60 else "outdated"
            return result
    return Audit("dead", 0, [{"code": "down", "ru": "Сайт не открывается", "uk": "він не відкривається"}], target)
