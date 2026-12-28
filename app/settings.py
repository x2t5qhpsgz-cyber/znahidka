"""Настройки пользователя: проверяются, сохраняются в базе, доступны сразу после изменения."""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from . import config
from .db import db

FIRST_TEMPLATE = """Добрий день! Мене звати {імя}, я представляю {моя_компанія}. Ми створюємо сайти для бізнесу.

{причина} Сайт допоміг би клієнтам швидко знайти ваші послуги, ціни та контакти, а вам — отримувати більше звернень.

Чи можу я надіслати вам коротку пропозицію з прикладами та орієнтовною вартістю?

Якщо ця тема неактуальна, просто дайте знати, і я більше не турбуватиму."""

FOLLOWUP_TEMPLATE = """Добрий день! Це {імя}, {моя_компанія}. Нагадаю про свою пропозицію щодо сайту для «{компанія}».

Чи актуальна для вас ця тема? Якщо зручніше, можемо коротко обговорити все телефоном.

Якщо ні, просто дайте знати, і я більше не турбуватиму."""

PLACEHOLDERS = {"імя", "моя_компанія", "компанія", "місто", "причина", "послуги", "ціна_від"}


class Service(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(max_length=80)
    price_from: int = Field(ge=0, le=100_000_000)
    price_to: int = Field(ge=0, le=100_000_000)
    term: str = Field(default="", max_length=60)

    @model_validator(mode="after")
    def _order(self):
        if self.price_to and self.price_to < self.price_from:
            raise ValueError("цена «до» меньше цены «от»")
        return self


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    # Кто пишет
    manager_name: str = Field(default="Олена", max_length=60)
    sender_name: str = Field(default="", max_length=60)
    sender_gender: Literal["f", "m"] = "f"
    company_name: str = Field(default="", max_length=120)
    company_contacts: str = Field(default="", max_length=200)
    services_description: str = Field(default="", max_length=3000)

    # Цены
    currency: Literal["UAH", "USD", "EUR"] = "UAH"
    services: list[Service] = Field(default_factory=lambda: [
        Service(name="Лендінг", price_from=15000, price_to=30000, term="7–14 днів"),
        Service(name="Сайт компанії", price_from=25000, price_to=60000, term="2–4 тижні"),
        Service(name="Інтернет-магазин", price_from=45000, price_to=120000, term="4–8 тижнів"),
    ], max_length=12)
    min_price: int = Field(default=15000, ge=0, le=100_000_000)
    max_price: int = Field(default=120000, ge=0, le=100_000_000)

    # Поиск
    categories: list[str] = Field(default_factory=lambda: ["beauty", "barber", "food", "dental", "fitness"])
    cities: list[str] = Field(default_factory=lambda: ["kyiv", "lviv"])
    leads_per_day: int = Field(default=30, ge=1, le=300)
    sources: list[str] = Field(default_factory=lambda: ["open", "google", "web", "olx", "instagram", "facebook", "catalogs"])
    require_contact: bool = True

    # Общение
    tone: Literal["friendly", "business", "brief", "custom"] = "friendly"
    tone_custom: str = Field(default="", max_length=600)
    first_template: str = Field(default=FIRST_TEMPLATE, max_length=2000)
    followup_template: str = Field(default=FOLLOWUP_TEMPLATE, max_length=2000)
    email_subject: str = Field(default="Сайт для «{компанія}»", max_length=150)
    personalize: bool = True
    channels: list[str] = Field(default_factory=lambda: ["email", "telegram", "instagram", "facebook", "viber", "whatsapp"])
    first_per_day: int = Field(default=15, ge=1, le=40)      # потолок намеренно низкий: это не рассылка
    min_gap_minutes: int = Field(default=8, ge=3, le=240)
    followup_days: int = Field(default=3, ge=1, le=30)
    max_followups: int = Field(default=1, ge=0, le=2)

    # Рабочее время (Киев)
    work_days: list[int] = Field(default_factory=lambda: [0, 1, 2, 3, 4])
    work_from: str = "09:30"
    work_to: str = "18:00"

    # Контроль
    approval: Literal["all", "first", "auto"] = "all"
    ai_model: Literal["claude-opus-5-6", "claude-sonnet-5-6", "claude-haiku-5-5"] = "claude-opus-5-6"
    ai_budget_usd: float = Field(default=3.0, ge=0.1, le=200)
    dictionary: list[str] = Field(default_factory=list, max_length=500)

    @field_validator("cities")
    @classmethod
    def _cities(cls, v):
        return [c for c in dict.fromkeys(v) if c in config.CITIES]

    @field_validator("categories")
    @classmethod
    def _categories(cls, v):
        return [c for c in dict.fromkeys(v) if c in config.CATEGORIES]

    @field_validator("channels")
    @classmethod
    def _channels(cls, v):
        return [c for c in dict.fromkeys(v) if c in config.CHANNELS]

    @field_validator("sources")
    @classmethod
    def _sources(cls, v):
        return [s for s in dict.fromkeys(v) if s in config.SOURCES and s != "manual"]

    @field_validator("work_days")
    @classmethod
    def _days(cls, v):
        return sorted({d for d in v if 0 <= d <= 6})

    @field_validator("work_from", "work_to")
    @classmethod
    def _time(cls, v):
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", v):
            raise ValueError("время в формате ЧЧ:ММ")
        return v

    @field_validator("first_template", "followup_template", "email_subject")
    @classmethod
    def _placeholders(cls, v):
        unknown = {p for p in re.findall(r"\{([^{}]*)\}", v)} - PLACEHOLDERS
        if unknown:
            raise ValueError("неизвестная подстановка: " + ", ".join("{%s}" % u for u in sorted(unknown)))
        return v

    @model_validator(mode="after")
    def _ranges(self):
        if self.max_price < self.min_price:
            raise ValueError("максимальная стоимость меньше минимальной")
        if self.work_to <= self.work_from:
            raise ValueError("конец рабочего дня раньше начала")
        return self

    # ---------------------------------------------------------------------
    def working_now(self, now: datetime | None = None) -> bool:
        now = (now or datetime.now(config.TZ)).astimezone(config.TZ)
        return now.weekday() in self.work_days and self.work_from <= now.strftime("%H:%M") < self.work_to

    def next_start(self, now: datetime | None = None) -> datetime | None:
        """Когда начнётся ближайшее рабочее окно (None, если дни не выбраны)."""
        now = (now or datetime.now(config.TZ)).astimezone(config.TZ)
        h, m = map(int, self.work_from.split(":"))
        for shift in range(8):
            day = now + timedelta(days=shift)
            start = day.replace(hour=h, minute=m, second=0, microsecond=0)
            if day.weekday() in self.work_days and start > now:
                return start
        return None

    def missing(self) -> list[str]:
        """Без чего нельзя представляться клиентам."""
        out = []
        if not self.sender_name:
            out.append("sender_name")
        if not self.company_name:
            out.append("company_name")
        if not self.services_description:
            out.append("services_description")
        if not self.cities:
            out.append("cities")
        if not self.categories:
            out.append("categories")
        return out


def load() -> Settings:
    raw = db.get("settings", {})
    known = {k: v for k, v in raw.items() if k in Settings.model_fields}
    return Settings.model_validate(known)


def save(patch: dict) -> Settings:
    current = load().model_dump()
    merged = Settings.model_validate({**current, **patch})
    db.put("settings", merged.model_dump())
    return merged
