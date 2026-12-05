"""Optional semantic layer for Knowledge.

Uses OpenRouter's OpenAI-compatible embeddings endpoint (via the already
installed `openai` package) and stores vectors locally in SQLite. Search is
cosine similarity with optional `source` metadata filtering. Degrades
gracefully to no semantic results when no API key/model is available.
"""
from __future__ import annotations

import json
import os
import pathlib
import sqlite3

import numpy as np
from openai import AsyncOpenAI

DB = pathlib.Path.home() / ".v-mind-next" / "knowledge.db"
EMBED_MODEL = os.environ.get("V_MIND_EMBED_MODEL", "openai/text-embedding-3-small")


def _config():
    try:
        return json.loads((pathlib.Path.home() / ".v-mind" / "config.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


def _client():
    cfg = _config()
    base = os.environ.get("V_MIND_API_BASE") or cfg.get("api_base") or "https://openrouter.ai/api/v1"
    key = os.environ.get("V_MIND_API_KEY") or cfg.get("api_key") or ""
    return AsyncOpenAI(api_key=key or "sk-placeholder", base_url=base)


def _conn():
    DB.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(str(DB))
    c.execute("CREATE TABLE IF NOT EXISTS kb_vec (id TEXT PRIMARY KEY, source TEXT, vec BLOB)")
    return c


async def embed(texts):
    r = await _client().embeddings.create(model=EMBED_MODEL, input=texts)
    return [np.asarray(d.embedding, dtype=np.float32) for d in r.data]


async def index_chunks(chunks, source=""):
    """chunks: list of (row_id, body_text). Returns a status string."""
    try:
        vecs = await embed([body for _rid, body in chunks])
    except Exception as e:
        return f"semantic index skipped: {e}"
    c = _conn()
    try:
        with c:
            for (rid, _body), v in zip(chunks, vecs):
                c.execute(
                    "INSERT OR REPLACE INTO kb_vec(id, source, vec) VALUES (?,?,?)",
                    (rid, source or "", v.astype(np.float32).tobytes()),
                )
    except Exception as e:
        return f"semantic index failed: {e}"
    finally:
        c.close()
    return f"indexed {len(vecs)} vectors"


async def search(query, limit=5, source=None):
    """Return [(row_id, cosine_score)] ranked, with optional source filter."""
    c = _conn()
    try:
        rows = c.execute("SELECT id, source, vec FROM kb_vec").fetchall()
    finally:
        c.close()
    if not rows:
        return []
    try:
        qv = (await embed([query]))[0]
    except Exception:
        return []
    out = []
    for rid, src, blob in rows:
        if source and src != source:
            continue
        v = np.frombuffer(blob, dtype=np.float32)
        if v.shape != qv.shape:
            continue
        denom = float(np.linalg.norm(v) * np.linalg.norm(qv)) or 1e-9
        out.append((rid, float(np.dot(v, qv) / denom)))
    out.sort(key=lambda x: -x[1])
    return out[: max(1, min(int(limit or 5), 20))]


def delete_vectors(did):
    c = _conn()
    try:
        with c:
            c.execute("DELETE FROM kb_vec WHERE id = ? OR id LIKE ?", (did, did + "#%"))
    finally:
        c.close()


def available():
    cfg = _config()
    return bool(os.environ.get("V_MIND_API_KEY") or cfg.get("api_key"))
