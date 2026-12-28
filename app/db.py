"""SQLite: одна потокобезопасная обёртка и схема."""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from contextlib import contextmanager
from typing import Any, Iterable

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS leads (
  id INTEGER PRIMARY KEY,
  created_at REAL NOT NULL,
  updated_at REAL NOT NULL,
  source TEXT NOT NULL,
  source_ref TEXT,
  source_url TEXT,
  dedupe TEXT,
  name TEXT,
  city TEXT,
  category TEXT,
  address TEXT,
  website TEXT,
  site_status TEXT NOT NULL DEFAULT 'unknown',
  site_score INTEGER,
  site_findings TEXT NOT NULL DEFAULT '[]',
  verified INTEGER NOT NULL DEFAULT 0,
  email TEXT, phone TEXT, telegram TEXT, instagram TEXT, facebook TEXT, olx TEXT,
  analysis TEXT NOT NULL DEFAULT '{}',
  status TEXT NOT NULL DEFAULT 'new',
  interest INTEGER NOT NULL DEFAULT 0,
  estimated_value INTEGER,
  deal_value INTEGER,
  notes TEXT NOT NULL DEFAULT '',
  channel TEXT,
  thread TEXT NOT NULL DEFAULT '{}',
  followups INTEGER NOT NULL DEFAULT 0,
  first_sent_at REAL, last_out_at REAL, last_in_at REAL,
  ai_paused INTEGER NOT NULL DEFAULT 0,
  needs_human TEXT,
  outreach_error TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS leads_ref ON leads(source, source_ref) WHERE source_ref IS NOT NULL;
CREATE INDEX IF NOT EXISTS leads_dedupe ON leads(dedupe);
CREATE INDEX IF NOT EXISTS leads_status ON leads(status, site_status);

CREATE TABLE IF NOT EXISTS messages (
  id INTEGER PRIMARY KEY,
  lead_id INTEGER NOT NULL REFERENCES leads(id) ON DELETE CASCADE,
  direction TEXT NOT NULL CHECK (direction IN ('out','in')),
  kind TEXT NOT NULL,
  channel TEXT NOT NULL,
  subject TEXT,
  body TEXT NOT NULL,
  status TEXT NOT NULL,
  author TEXT NOT NULL,
  quality TEXT NOT NULL DEFAULT '{}',
  quality_hash TEXT,
  external_id TEXT,
  error TEXT,
  hold_reason TEXT,
  created_at REAL NOT NULL,
  approved_at REAL,
  sent_at REAL
);
CREATE INDEX IF NOT EXISTS messages_lead ON messages(lead_id, created_at);
CREATE INDEX IF NOT EXISTS messages_status ON messages(status);
CREATE UNIQUE INDEX IF NOT EXISTS messages_ext ON messages(channel, external_id) WHERE external_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY, ts REAL NOT NULL, type TEXT NOT NULL,
  lead_id INTEGER, data TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS events_ts ON events(type, ts);

CREATE TABLE IF NOT EXISTS notifications (
  id INTEGER PRIMARY KEY, ts REAL NOT NULL, lead_id INTEGER, kind TEXT NOT NULL,
  title TEXT NOT NULL, body TEXT NOT NULL DEFAULT '', is_read INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS suppressed (hash TEXT PRIMARY KEY, ts REAL NOT NULL, reason TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS search_tasks (
  source TEXT NOT NULL, city TEXT NOT NULL, category TEXT NOT NULL,
  last_run REAL NOT NULL DEFAULT 0, seen INTEGER NOT NULL DEFAULT 0, found INTEGER NOT NULL DEFAULT 0,
  exhausted_at REAL, error TEXT, PRIMARY KEY (source, city, category)
);
CREATE TABLE IF NOT EXISTS seen_refs (source TEXT NOT NULL, ref TEXT NOT NULL, ts REAL NOT NULL, PRIMARY KEY (source, ref));

CREATE TABLE IF NOT EXISTS ai_usage (
  id INTEGER PRIMARY KEY, ts REAL NOT NULL, purpose TEXT NOT NULL, model TEXT NOT NULL,
  input INTEGER NOT NULL, output INTEGER NOT NULL, cache_read INTEGER NOT NULL, cache_write INTEGER NOT NULL,
  searches INTEGER NOT NULL, cost REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS ai_usage_ts ON ai_usage(ts);

CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS secrets (key TEXT PRIMARY KEY, value BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS sessions (hash TEXT PRIMARY KEY, expires REAL NOT NULL);
"""


class Database:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._conn: sqlite3.Connection | None = None
        self.rev = 0          # растёт при каждой записи: интерфейс узнаёт, что пора обновиться

    def open(self) -> None:
        with self._lock:
            if self._conn:
                return
            config.DATA.mkdir(parents=True, exist_ok=True)
            os.chmod(config.DATA, 0o700)
            path = config.DATA / "znahidka.db"
            conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
            os.chmod(path, 0o600)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA secure_delete=ON")   # удалённые данные клиентов затираются
            conn.executescript(SCHEMA)
            self._conn = conn

    def close(self) -> None:
        with self._lock:
            if self._conn:
                self._conn.close()
                self._conn = None

    @property
    def conn(self) -> sqlite3.Connection:
        if self._conn is None:
            self.open()
        assert self._conn
        return self._conn

    @contextmanager
    def tx(self):
        """Транзакция; вложенные вызовы присоединяются к внешней."""
        with self._lock:
            if self.conn.in_transaction:
                yield self
                return
            self.conn.execute("BEGIN IMMEDIATE")
            try:
                yield self
            except BaseException:
                self.conn.execute("ROLLBACK")
                raise
            self.conn.execute("COMMIT")
            self.rev += 1

    def run(self, sql: str, args: Iterable[Any] = ()) -> sqlite3.Cursor:
        with self._lock:
            cur = self.conn.execute(sql, tuple(args))
            if not self.conn.in_transaction:
                self.rev += 1
            return cur

    def all(self, sql: str, args: Iterable[Any] = ()) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self.conn.execute(sql, tuple(args)).fetchall()]

    def one(self, sql: str, args: Iterable[Any] = ()) -> dict | None:
        with self._lock:
            row = self.conn.execute(sql, tuple(args)).fetchone()
            return dict(row) if row else None

    def scalar(self, sql: str, args: Iterable[Any] = ()) -> Any:
        with self._lock:
            row = self.conn.execute(sql, tuple(args)).fetchone()
            return row[0] if row else None

    def insert(self, table: str, **values: Any) -> int:
        cols = ", ".join(values)
        marks = ", ".join("?" for _ in values)
        return int(self.run(f"INSERT INTO {table} ({cols}) VALUES ({marks})", values.values()).lastrowid or 0)

    def update(self, table: str, row_id: int, **values: Any) -> None:
        sets = ", ".join(f"{k}=?" for k in values)
        self.run(f"UPDATE {table} SET {sets} WHERE id=?", [*values.values(), row_id])

    # key-value -------------------------------------------------------------
    def get(self, key: str, default: Any = None) -> Any:
        raw = self.scalar("SELECT value FROM kv WHERE key=?", [key])
        return default if raw is None else json.loads(raw)

    def put(self, key: str, value: Any) -> None:
        self.run("INSERT INTO kv(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                 [key, json.dumps(value, ensure_ascii=False)])


db = Database()


def event(etype: str, lead_id: int | None = None, **data: Any) -> None:
    db.insert("events", ts=time.time(), type=etype, lead_id=lead_id, data=json.dumps(data, ensure_ascii=False))


def notify(kind: str, title: str, body: str = "", lead_id: int | None = None) -> None:
    db.insert("notifications", ts=time.time(), lead_id=lead_id, kind=kind, title=title, body=body)
