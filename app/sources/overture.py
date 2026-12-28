"""Открытая база бизнесов Overture Maps: страницы Facebook, Microsoft, Foursquare.

Публикуется ежемесячно, лицензии CDLA-Permissive-2.0 / Apache-2.0 / CC0: можно хранить и использовать
в коммерческих целях. Для каждого города один раз скачивается срез (несколько секунд), дальше поиск локальный.
"""
from __future__ import annotations

import logging
import math
import re
import threading
import time
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import duckdb
import httpx

from .. import config
from ..db import db
from .base import Candidate, SourceError

log = logging.getLogger("overture")
BUCKET = "https://overturemaps-us-west-2.s3.us-west-2.amazonaws.com/"
S3 = "s3://overturemaps-us-west-2/release/{release}/theme=places/type=place/*"
MIN_CONFIDENCE = 0.55
_lock = threading.Lock()      # один срез за раз: не перегружаем ни сеть, ни компьютер


def latest_release() -> str:
    cached = db.get("overture_release") or {}
    if cached.get("ts", 0) > time.time() - 7 * 86400:
        return cached["name"]
    try:
        r = httpx.get(BUCKET, params={"list-type": "2", "prefix": "release/", "delimiter": "/"}, timeout=20)
        r.raise_for_status()
        names = sorted(re.findall(r"<Prefix>release/(\d{4}-\d\d-\d\d\.\d+)/</Prefix>", r.text))
        if not names:
            raise ValueError("пустой список")
        db.put("overture_release", {"name": names[-1], "ts": time.time()})
        return names[-1]
    except (httpx.HTTPError, ValueError) as e:
        if cached:
            return cached["name"]
        raise SourceError("Нет связи с открытой базой бизнесов") from e


def _files(release: str) -> list[dict]:
    """Каталог STAC говорит, какой файл покрывает какую область: читаем один файл вместо шестнадцати."""
    cached = db.get("overture_files") or {}
    if cached.get("release") == release:
        return cached["files"]
    root = f"https://stac.overturemaps.org/{release}/places/place/collection.json"
    with httpx.Client(timeout=20) as client:
        links = [l["href"] for l in client.get(root).raise_for_status().json()["links"] if l["rel"] == "item"]
        files = []
        for href in links:
            item = client.get(urljoin(root, href)).raise_for_status().json()
            urls = [a["href"] for a in item["assets"].values() if urlsplit(a["href"]).hostname == urlsplit(BUCKET).hostname]
            files.append({"bbox": item["bbox"], "url": urls[0]})
    db.put("overture_files", {"release": release, "files": files})
    return files


def _paths(release: str, box: tuple[float, float, float, float]) -> list[str]:
    try:
        hit = [f["url"] for f in _files(release)
               if f["bbox"][0] <= box[2] and f["bbox"][2] >= box[0] and f["bbox"][1] <= box[3] and f["bbox"][3] >= box[1]]
        if hit:
            return hit
    except (httpx.HTTPError, KeyError, IndexError, ValueError) as e:
        log.warning("каталог Overture недоступен: %s", e)
    return [S3.format(release=release)]


def _slice(city: config.City) -> Path:
    folder = config.DATA / "places"
    folder.mkdir(parents=True, exist_ok=True)
    existing = sorted(folder.glob(f"{city.key}__*.parquet"))
    if existing and existing[-1].stat().st_mtime > time.time() - 45 * 86400:
        return existing[-1]
    release = latest_release()
    path = folder / f"{city.key}__{release}.parquet"
    if path.exists():
        path.touch()
        return path
    dy = city.radius_km / 111.0
    dx = city.radius_km / (111.0 * math.cos(math.radians(city.lat)))
    box = (city.lon - dx, city.lat - dy, city.lon + dx, city.lat + dy)
    tmp = path.with_suffix(".tmp")
    con = duckdb.connect()
    timer = threading.Timer(180, con.interrupt)
    timer.start()
    try:
        con.execute("INSTALL httpfs; LOAD httpfs; SET s3_region='us-west-2'; SET threads=8;")
        con.execute(f"""
            COPY (
              SELECT id, names."primary" AS name, confidence, basic_category, taxonomy."primary" AS primary_category,
                     websites, emails, phones, socials, addresses[1].freeform AS address, addresses[1].locality AS locality,
                     brand.wikidata AS brand, operating_status
              FROM read_parquet({_paths(release, box)!r})
              WHERE bbox.xmin BETWEEN {box[0]} AND {box[2]} AND bbox.ymin BETWEEN {box[1]} AND {box[3]}
                AND confidence >= {MIN_CONFIDENCE} AND addresses[1].country = 'UA'
            ) TO '{str(tmp).replace("'", "''")}' (FORMAT parquet)""")
        tmp.replace(path)
        for old in existing:
            old.unlink(missing_ok=True)
        return path
    except duckdb.Error as e:
        tmp.unlink(missing_ok=True)
        log.warning("overture %s: %s", city.key, e)
        if existing:
            return existing[-1]
        raise SourceError(f"Не удалось загрузить базу для города {city.ru}, попробую позже") from e
    finally:
        timer.cancel()
        con.close()


def search(city_key: str, category_key: str, limit: int, offset: int = 0) -> list[Candidate]:
    city, cat = config.CITIES[city_key], config.CATEGORIES[category_key]
    with _lock:
        path = _slice(city)
    con = duckdb.connect()
    try:
        # Сначала компании без сайта, среди них — с почтой (им AI может написать сам), затем с сайтом на проверку.
        rows = con.execute("""
            WITH p AS (
              SELECT *, count(*) OVER (PARTITION BY lower(name)) AS branches,
                     coalesce(len(websites), 0) = 0 AS nosite, coalesce(len(emails), 0) > 0 AS has_email
              FROM read_parquet(?)
              WHERE name IS NOT NULL AND brand IS NULL
                AND (operating_status IS NULL OR operating_status = 'open')
                AND (basic_category IN (SELECT unnest(?)) OR primary_category IN (SELECT unnest(?)))
            )
            SELECT id, name, websites, emails, phones, socials, address, locality FROM p
            WHERE branches <= 3
            ORDER BY (row_number() OVER (PARTITION BY nosite ORDER BY has_email DESC, confidence DESC, id)) * (CASE WHEN nosite THEN 1 ELSE 3 END), id
            LIMIT ? OFFSET ?""", [str(path), list(cat.basic), list(cat.primary), limit, offset]).fetchall()
    except duckdb.Error as e:
        raise SourceError("Файл базы повреждён, удалите папку data/places") from e
    finally:
        con.close()
    out = []
    for pid, name, sites, emails, phones, socials, address, locality in rows:
        social = {("instagram" if "instagram.com" in s else "facebook" if "facebook.com" in s else "other"): s for s in socials or []}
        out.append(Candidate(
            source="open", ref=pid, name=name.strip(), city=city_key, category=category_key,
            website=(sites or [None])[0], email=(emails or [None])[0], phone=(phones or [None])[0],
            facebook=social.get("facebook"), instagram=social.get("instagram"),
            address=", ".join(x for x in (address, locality) if x) or None, url=social.get("facebook"),
        ))
    return out
