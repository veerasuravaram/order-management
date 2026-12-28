"""SQLite access. Every query goes through Db.execute."""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from opentelemetry.trace import SpanKind, Tracer

SCHEMA = """
CREATE TABLE IF NOT EXISTS roles (
  id   TEXT PRIMARY KEY,
  name TEXT NOT NULL UNIQUE CHECK (name IN ('admin', 'inventory_specialist'))
);
CREATE TABLE IF NOT EXISTS users (
  id                   TEXT PRIMARY KEY,
  username             TEXT NOT NULL UNIQUE COLLATE NOCASE,
  first_name           TEXT NOT NULL,
  last_name            TEXT NOT NULL,
  role_id              TEXT NOT NULL REFERENCES roles(id),
  password_hash        TEXT NOT NULL,
  must_change_password INTEGER NOT NULL DEFAULT 1 CHECK (must_change_password IN (0, 1)),
  profile_pic          TEXT
);
CREATE TABLE IF NOT EXISTS sessions (
  token_hash TEXT PRIMARY KEY,
  user_id    TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  expires_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS sessions_user ON sessions(user_id);
CREATE TABLE IF NOT EXISTS vendors (
  id             TEXT PRIMARY KEY,
  name           TEXT NOT NULL,
  address        TEXT NOT NULL DEFAULT '',
  description    TEXT NOT NULL DEFAULT '',
  contact_person TEXT NOT NULL DEFAULT '',
  image          TEXT
);
CREATE TABLE IF NOT EXISTS items (
  id          TEXT PRIMARY KEY,
  name        TEXT NOT NULL,
  type        TEXT NOT NULL,
  vendor_id   TEXT NOT NULL REFERENCES vendors(id) ON DELETE RESTRICT,
  qty         REAL NOT NULL CHECK (qty >= 0),
  unit        TEXT NOT NULL,
  reorder_at  REAL NOT NULL CHECK (reorder_at >= 0),
  used_for    TEXT NOT NULL DEFAULT '',
  description TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS items_vendor ON items(vendor_id);
"""


class Db:
    def __init__(self, path: Path, tracer: Tracer):
        self._tracer = tracer
        # A request's dependency and handler can run on different worker
        # threads, one after the other, so the same-thread check is off.
        self._conn = sqlite3.connect(
            path, isolation_level=None, timeout=5, check_same_thread=False
        )
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")

    def create_schema(self) -> None:
        self._conn.execute("PRAGMA journal_mode = WAL")
        self._conn.executescript(SCHEMA)

    def execute(self, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
        """Run one query in its own span. Values are never put in the span."""
        text = " ".join(sql.split())
        operation = text.split(" ", 1)[0].upper()
        with self._tracer.start_as_current_span(
            f"sqlite {operation}",
            kind=SpanKind.CLIENT,
            attributes={
                "db.system.name": "sqlite",
                "db.operation.name": operation,
                "db.query.text": text,
            },
        ):
            return self._conn.execute(sql, params).fetchall()

    def one(self, sql: str, params: tuple = ()) -> sqlite3.Row | None:
        rows = self.execute(sql, params)
        return rows[0] if rows else None

    @contextmanager
    def transaction(self) -> Iterator[None]:
        """Take the write lock first, so a check and its write can't be split."""
        self.execute("BEGIN IMMEDIATE")
        try:
            yield
        except BaseException:
            self.execute("ROLLBACK")
            raise
        self.execute("COMMIT")

    def close(self) -> None:
        self._conn.close()
