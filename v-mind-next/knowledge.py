"""Local knowledge base using SQLite FTS5 — no external dependencies.

Documents are split into overlapping chunks and indexed with FTS5, giving
keyword/phrase/prefix search with relevance ranking and highlighted snippets.
"""
from __future__ import annotations

import pathlib
import re
import sqlite3
import uuid

DB = pathlib.Path.home() / ".v-mind-next" / "knowledge.db"
CHUNK_CHARS = 1200
CHUNK_OVERLAP = 200


def _conn():
    DB.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(str(DB))
    c.execute(
        "CREATE VIRTUAL TABLE IF NOT EXISTS kb USING fts5("
        "id UNINDEXED, title, body, tokenize='unicode61')"
    )
    return c


def _chunks(text):
    text = (text or "").strip()
    if not text:
        return []
    out, start = [], 0
    while start < len(text):
        end = min(start + CHUNK_CHARS, len(text))
        out.append(text[start:end].strip())
        if end >= len(text):
            break
        start = end - CHUNK_OVERLAP
    return [c for c in out if c]


def _safe_query(q):
    # FTS5 query syntax is strict; keep only safe word tokens joined by implicit AND.
    words = re.findall(r"[A-Za-z0-9_]+", (q or "").lower())
    return " ".join(words[:20])


async def add_document(title, text, source=""):
    did = "kb_" + uuid.uuid4().hex[:10]
    parts = _chunks(text)
    if not parts:
        return "Error: empty text"
    c = _conn()
    try:
        indexed = []
        with c:
            for i, part in enumerate(parts):
                rid = f"{did}#{i}"
                body = f"[{source}] {part}" if source else part
                c.execute(
                    "INSERT INTO kb(id, title, body) VALUES (?,?,?)",
                    (rid, (title or "Untitled").strip()[:120], body),
                )
                indexed.append((rid, body))
        # Optional semantic vectors (graceful when unavailable).
        try:
            import semantic as SM
            if SM.available():
                await SM.index_chunks(indexed, source)
        except Exception:
            pass
        return f"Added knowledge document {did} ({len(parts)} chunks)"
    except Exception as e:
        return f"Error: {e}"
    finally:
        c.close()


async def search(query, limit=5):
    q = _safe_query(query)
    if not q:
        return "(no search terms)"
    c = _conn()
    try:
        rows = c.execute(
            "SELECT id, title, snippet(kb, 2, '<mark>', '</mark>', '…', 18), bm25(kb) "
            "FROM kb WHERE kb MATCH ? ORDER BY rank LIMIT ?",
            (q, max(1, min(int(limit or 5), 20))),
        ).fetchall()
        if not rows:
            return "(no matches)"
        seen, out = set(), []
        for rid, title, snip, _score in rows:
            did = rid.split("#", 1)[0]
            if did in seen:
                continue
            seen.add(did)
            out.append(f"[{did}] {title}: {snip}")
        return "\n\n".join(out)
    except Exception as e:
        return f"Error: {e}"
    finally:
        c.close()


async def list_documents():
    c = _conn()
    try:
        rows = c.execute("SELECT id, title, COUNT(*) FROM kb GROUP BY substr(id,1,instr(id,'#')-1) ORDER BY title").fetchall()
        out, seen = [], set()
        for rid, title, count in rows:
            did = rid.split("#", 1)[0]
            if did in seen:
                continue
            seen.add(did)
            out.append(f"{did}  {title}  ({count} chunks)")
        return "\n".join(out) or "(empty)"
    except Exception as e:
        return f"Error: {e}"
    finally:
        c.close()


async def delete_document(did):
    c = _conn()
    try:
        with c:
            cur = c.execute("DELETE FROM kb WHERE id = ? OR id LIKE ?", (did, did + "#%"))
        try:
            import semantic as SM
            SM.delete_vectors(did)
        except Exception:
            pass
        return f"Deleted knowledge document {did}" if cur.rowcount else f"Error: {did} not found"
    except Exception as e:
        return f"Error: {e}"
    finally:
        c.close()
