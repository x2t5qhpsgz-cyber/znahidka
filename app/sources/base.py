from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Candidate:
    """Компания, найденная источником, до проверки сайта."""
    source: str
    ref: str
    name: str
    city: str
    category: str
    website: str | None = None
    email: str | None = None
    phone: str | None = None
    telegram: str | None = None
    instagram: str | None = None
    facebook: str | None = None
    olx: str | None = None
    address: str | None = None
    url: str | None = None
    note: str = ""
    # Google разрешает хранить только place_id: остальное показываем, но не записываем.
    ephemeral: bool = False


class SourceError(Exception):
    def __init__(self, message: str, *, permanent: bool = False):
        super().__init__(message)
        self.message, self.permanent = message, permanent
