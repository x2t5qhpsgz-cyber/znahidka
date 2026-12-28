"""Google Maps через официальный Places API (New).

Правила Google разрешают хранить только place_id. Поэтому в базу попадает лишь он, а название,
телефон и адрес запрашиваются заново для показа и живут в оперативной памяти.
"""
from __future__ import annotations

import asyncio
import re
import time

import httpx

from .. import config, vault
from ..db import db
from .base import Candidate, SourceError

API = "https://places.googleapis.com/v1/"
FIELDS = "id,displayName,formattedAddress,websiteUri,nationalPhoneNumber,internationalPhoneNumber,rating,userRatingCount,googleMapsUri,businessStatus"
TTL = 12 * 3600
_cache: dict[str, tuple[float, dict]] = {}
transport: httpx.AsyncBaseTransport | None = None      # подменяется в тестах


def available() -> bool:
    return vault.get("google_key") is not None


def _client(key: str) -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=20, transport=transport, headers={"X-Goog-Api-Key": key})


def _explain(r: httpx.Response) -> str:
    try:
        return r.json()["error"]["message"][:200]
    except Exception:
        return f"код {r.status_code}"


async def check(key: str) -> None:
    async with _client(key) as c:
        try:
            r = await c.post(API + "places:searchText", json={"textQuery": "кафе Львів", "pageSize": 1},
                             headers={"X-Goog-FieldMask": "places.id"})
        except httpx.HTTPError as e:
            raise SourceError("Нет связи с Google") from e
    if r.status_code != 200:
        raise SourceError("Google не принял ключ: " + _explain(r), permanent=True)


def _remember(p: dict) -> dict:
    info = {
        "name": (p.get("displayName") or {}).get("text"), "address": p.get("formattedAddress"), "website": p.get("websiteUri"),
        "phone": re.sub(r"[^\d+]", "", p.get("internationalPhoneNumber") or "") or None, "rating": p.get("rating"),
        "reviews": p.get("userRatingCount"), "maps_url": p.get("googleMapsUri"),
        "closed": p.get("businessStatus") in ("CLOSED_PERMANENTLY", "CLOSED_TEMPORARILY"),
    }
    _cache[p["id"]] = (time.time(), info)
    return info


async def search(city_key: str, category_key: str, limit: int) -> list[Candidate]:
    key = vault.get("google_key")
    if not key:
        raise SourceError("Google Maps не подключён", permanent=True)
    city, cat = config.CITIES[city_key], config.CATEGORIES[category_key]
    found: list[Candidate] = []
    token: str | None = None
    body = {"textQuery": f"{cat.query_uk} {city.uk}", "languageCode": "uk", "regionCode": "UA", "pageSize": 20,
            "locationBias": {"circle": {"center": {"latitude": city.lat, "longitude": city.lon},
                                        "radius": min(city.radius_km * 1000, 50000)}}}
    mask = ",".join("places." + f for f in FIELDS.split(",")) + ",nextPageToken"
    async with _client(key) as c:
        for _ in range(3):
            try:
                r = await c.post(API + "places:searchText", json={**body, **({"pageToken": token} if token else {})},
                                 headers={"X-Goog-FieldMask": mask})
            except httpx.HTTPError as e:
                raise SourceError("Нет связи с Google Maps") from e
            if r.status_code != 200:
                raise SourceError("Google Maps: " + _explain(r), permanent=r.status_code in (400, 401, 403))
            data = r.json()
            for p in data.get("places", []):
                info = _remember(p)
                if info["closed"] or not info["name"]:
                    continue
                found.append(Candidate(source="google", ref=p["id"], name=info["name"], city=city_key, category=category_key,
                                       website=info["website"], phone=info["phone"], address=info["address"],
                                       url=info["maps_url"], ephemeral=True))
            token = data.get("nextPageToken")
            if not token or len(found) >= limit:
                break
    return found[:limit]


async def details(place_id: str) -> dict | None:
    hit = _cache.get(place_id)
    if hit and hit[0] > time.time() - TTL:
        return hit[1]
    key = vault.get("google_key")
    if not key:
        return None
    async with _client(key) as c:
        try:
            r = await c.get(f"{API}places/{place_id}", params={"languageCode": "uk", "regionCode": "UA"},
                            headers={"X-Goog-FieldMask": FIELDS})
        except httpx.HTTPError:
            return None
    if r.status_code != 200:
        return None
    return _remember(r.json())


async def hydrate(rows: list[dict]) -> list[dict]:
    """Дополняет строки CRM живыми данными Google. В базу ничего не пишет."""
    targets = [r for r in rows if r["source"] == "google" and not r["name"]]
    infos = await asyncio.gather(*(details(r["source_ref"]) for r in targets))
    for row, info in zip(targets, infos):
        row["live"] = True
        if info:
            row["name"] = info["name"]
            row["phone"] = row["phone"] or info["phone"]
            row["address"] = row["address"] or info["address"]
            row["website"] = row["website"] or info["website"]
            row["source_url"] = info["maps_url"]
            row["rating"], row["reviews"] = info["rating"], info["reviews"]
    return rows


def forget() -> None:
    _cache.clear()
    db.run("DELETE FROM seen_refs WHERE source='google'")
