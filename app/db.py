"""SQLite 저장소. Docker 볼륨(/app/data)에 두어 재배포 후에도 남는다."""
import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

SCHEMA_VERSION = 1

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS rooms (
    code TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS members (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    room_code TEXT NOT NULL REFERENCES rooms(code) ON DELETE CASCADE,
    name TEXT NOT NULL,
    position INTEGER NOT NULL,
    UNIQUE (room_code, name)
);
CREATE TABLE IF NOT EXISTS bills (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    room_code TEXT NOT NULL REFERENCES rooms(code) ON DELETE CASCADE,
    payer TEXT NOT NULL,
    title TEXT NOT NULL,
    source TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS bill_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    bill_id INTEGER NOT NULL REFERENCES bills(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    price INTEGER NOT NULL,
    consumers TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS counters (name TEXT PRIMARY KEY, value INTEGER NOT NULL);
"""


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as c:
            c.executescript(SCHEMA)
            c.execute("INSERT OR IGNORE INTO meta VALUES ('schema', ?)", (str(SCHEMA_VERSION),))

    @contextmanager
    def _conn(self):
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    # ---- 상태 ----
    def schema_version(self) -> int:
        with self._conn() as c:
            return int(c.execute("SELECT value FROM meta WHERE key='schema'").fetchone()[0])

    # ---- 정산방 ----
    def code_exists(self, code: str) -> bool:
        with self._conn() as c:
            return c.execute("SELECT 1 FROM rooms WHERE code=?", (code,)).fetchone() is not None

    def create_room(self, code: str, name: str, members: list[str], now: str) -> None:
        with self._conn() as c:
            c.execute("INSERT INTO rooms VALUES (?, ?, ?)", (code, name, now))
            c.executemany(
                "INSERT INTO members (room_code, name, position) VALUES (?, ?, ?)",
                [(code, m, i) for i, m in enumerate(members)],
            )

    def get_room(self, code: str) -> dict | None:
        with self._conn() as c:
            room = c.execute("SELECT * FROM rooms WHERE code=?", (code,)).fetchone()
            if room is None:
                return None
            members = [r["name"] for r in c.execute(
                "SELECT name FROM members WHERE room_code=? ORDER BY position", (code,))]
            return {"code": room["code"], "name": room["name"], "created_at": room["created_at"],
                    "members": members}

    # ---- 결제 ----
    def add_bill(self, code: str, payer: str, title: str, source: str,
                 items: list[tuple[str, int, list[str]]], now: str) -> int:
        with self._conn() as c:
            cur = c.execute(
                "INSERT INTO bills (room_code, payer, title, source, created_at) VALUES (?, ?, ?, ?, ?)",
                (code, payer, title, source, now),
            )
            bill_id = cur.lastrowid
            c.executemany(
                "INSERT INTO bill_items (bill_id, name, price, consumers) VALUES (?, ?, ?, ?)",
                [(bill_id, n, p, json.dumps(e, ensure_ascii=False)) for n, p, e in items],
            )
            return bill_id

    def list_bills(self, code: str) -> list[dict]:
        with self._conn() as c:
            bills = [dict(r) for r in c.execute(
                "SELECT id, payer, title, source, created_at FROM bills WHERE room_code=? ORDER BY id",
                (code,))]
            for bill in bills:
                bill["items"] = [
                    {"name": r["name"], "price": r["price"], "consumers": json.loads(r["consumers"])}
                    for r in c.execute(
                        "SELECT name, price, consumers FROM bill_items WHERE bill_id=? ORDER BY id",
                        (bill["id"],))
                ]
            return bills

    def delete_bill(self, code: str, bill_id: int) -> bool:
        with self._conn() as c:
            cur = c.execute("DELETE FROM bills WHERE id=? AND room_code=?", (bill_id, code))
            return cur.rowcount == 1

    # ---- 운영 지표 ----
    def add_counts(self, counts: dict[str, int]) -> None:
        with self._conn() as c:
            c.executemany(
                "INSERT INTO counters VALUES (?, ?) "
                "ON CONFLICT(name) DO UPDATE SET value = value + excluded.value",
                list(counts.items()),
            )

    def counts(self) -> dict[str, int]:
        with self._conn() as c:
            return {r["name"]: r["value"] for r in c.execute("SELECT * FROM counters ORDER BY name")}
