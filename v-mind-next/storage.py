"""SQLite-backed session storage. Single source of truth for chat history."""
from __future__ import annotations
import json, sqlite3, threading, time
from pathlib import Path

DB = Path.home() / ".v-mind-next" / "v-mind.db"


class Store:
    def __init__(self):
        DB.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(DB), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript("""
            CREATE TABLE IF NOT EXISTS sessions (
                id TEXT PRIMARY KEY, name TEXT NOT NULL DEFAULT 'New chat',
                messages TEXT NOT NULL DEFAULT '[]',
                created_at REAL NOT NULL, updated_at REAL NOT NULL
            );
        """)
        self._conn.commit()

    def list(self):
        with self._lock:
            rows = self._conn.execute(
                "SELECT id,name,created_at,updated_at FROM sessions ORDER BY updated_at DESC"
            ).fetchall()
            return [dict(r) for r in rows]

    def load(self, sid):
        with self._lock:
            r = self._conn.execute("SELECT messages FROM sessions WHERE id=?", (sid,)).fetchone()
            return json.loads(r["messages"]) if r else None

    def save(self, sid, msgs, name=None):
        with self._lock:
            now = time.time()
            if name is None:
                row = self._conn.execute("SELECT name FROM sessions WHERE id=?", (sid,)).fetchone()
                name = row["name"] if row else "New chat"
            self._conn.execute(
                """INSERT INTO sessions (id,name,messages,created_at,updated_at) VALUES (?,?,?,?,?)
                   ON CONFLICT(id) DO UPDATE SET name=excluded.name, messages=excluded.messages, updated_at=excluded.updated_at""",
                (sid, name, json.dumps(msgs), now, now),
            )
            self._conn.commit()

    def delete(self, sid):
        with self._lock:
            self._conn.execute("DELETE FROM sessions WHERE id=?", (sid,))
            self._conn.commit()

    def rename(self, sid, name):
        self.save(sid, self.load(sid) or [], name)


STORE = Store()
