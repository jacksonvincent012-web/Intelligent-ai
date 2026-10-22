"""V-Mind Next — minimal, reliable prototype."""
from __future__ import annotations
import json, os, uuid
from pathlib import Path
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
import agent as A
import storage as S

PORT = int(os.environ.get("V_MIND_PORT", "8010"))

@asynccontextmanager
async def lifespan(app):
    yield

app = FastAPI(lifespan=lifespan)
BASE = Path(__file__).parent
app.mount("/static", StaticFiles(directory=str(BASE / "static")), name="static")

@app.get("/")
async def index():
    return HTMLResponse((BASE / "static" / "index.html").read_text(encoding="utf-8"))

@app.get("/api/health")
async def health():
    return {"ok": True, "port": PORT}

@app.get("/api/status")
async def status():
    import urllib.request
    ollama = False
    try:
        urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=2); ollama = True
    except Exception:
        pass
    return {"backend": "remote", "model": A.get_agent().model, "ollama": ollama, "tools": len(__import__("tools").TOOLS)}

@app.get("/api/sessions")
async def list_sessions():
    return {"sessions": S.STORE.list()}

@app.get("/api/sessions/{sid}")
async def get_session(sid):
    msgs = S.STORE.load(sid)
    if msgs is None:
        return JSONResponse({"error": "not found"}, status_code=404)
    return {"id": sid, "messages": msgs}

@app.delete("/api/sessions/{sid}")
async def del_session(sid):
    S.STORE.delete(sid)
    return {"ok": True}

@app.post("/api/sessions")
async def create_session(req: Request):
    body = await req.json() if False else {}
    try: body = await req.json()
    except Exception: body = {}
    sid = body.get("id") or str(uuid.uuid4())
    name = (body.get("name") or "New chat").strip() or "New chat"
    S.STORE.save(sid, [], name)
    return {"id": sid, "name": name}

@app.post("/api/sessions/{sid}/rename")
async def rename_session(sid, req: Request):
    try: body = await req.json()
    except Exception: body = {}
    name = (body.get("name") or "").strip()
    if not name:
        return JSONResponse({"error": "name required"}, status_code=400)
    S.STORE.rename(sid, name)
    return {"ok": True, "name": name}

@app.post("/api/chat/stream")
async def chat_stream(req: Request):
    body = await req.json()
    msg = body.get("message", "")
    sid = body.get("session_id") or str(uuid.uuid4())
    fast = bool(body.get("fast", False))
    mode = body.get("mode", "ask")

    msgs = S.STORE.load(sid)
    if msgs is None:
        msgs = [{"role": "system", "content": A.SYSTEM}]
        S.STORE.save(sid, msgs, "New chat")
    if not msgs or msgs[0].get("role") != "system":
        msgs = [{"role": "system", "content": A.SYSTEM}] + msgs
    msgs.append({"role": "user", "content": msg})

    async def evgen():
        async for ev in A.get_agent().run_stream(msgs, fast=fast, mode=mode):
            yield json.dumps(ev) + "\n"
        S.STORE.save(sid, msgs)

    return StreamingResponse(evgen(), media_type="text/event-stream")

# ---------- settings / models ----------
@app.get("/api/models")
async def models():
    import urllib.request
    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=3) as r:
            d = json.loads(r.read())
        local = [m["name"] for m in d.get("models", [])]
    except Exception:
        local = []
    return {"model": A.get_agent().model, "local_models": local, "free_models": A.FALLBACKS + [A.FREE_DEFAULT]}

@app.post("/api/models")
async def set_model(req: Request):
    body = await req.json()
    m = body.get("model", "")
    if m:
        A.get_agent().model = m
        os.environ["V_MIND_MODEL"] = m
        return {"ok": True, "model": m}
    return JSONResponse({"ok": False, "error": "no model"}, status_code=400)

@app.get("/api/settings")
async def get_settings():
    return {"model": A.get_agent().model, "temperature": 0.3, "backend": "auto"}

@app.post("/api/settings")
async def set_settings(req: Request):
    body = await req.json()
    if body.get("api_key"):
        os.environ["V_MIND_API_KEY"] = body["api_key"]
        A.get_agent().client.api_key = body["api_key"]
    return {"ok": True}

# ---------- files / git / system ----------
@app.get("/api/fs")
async def fs_list(path: str = "."):
    import tools as T
    return {"result": await T.list_dir(path)}

@app.get("/api/fs/tree")
async def fs_tree(path: str = ".", depth: int = 3):
    import tools as T
    return {"result": await T.file_tree(path, depth)}

@app.get("/api/git/status")
async def git_status(path: str = "."):
    import tools as T
    return {"result": await T.git_status(path)}

@app.get("/api/git/diff")
async def git_diff(path: str = ".", staged: bool = False):
    import tools as T
    return {"result": await T.git_diff(path, staged)}

@app.get("/api/git/log")
async def git_log(path: str = ".", n: int = 10):
    import tools as T
    return {"result": await T.git_log(path, n)}

@app.get("/api/system")
async def system():
    import tools as T
    return {"result": await T.system_info()}

@app.get("/api/processes")
async def processes(filter: str = ""):
    import tools as T
    return {"result": await T.list_processes(filter)}

@app.get("/api/clipboard")
async def clip_read():
    import tools as T
    return {"result": await T.clipboard_read()}

@app.post("/api/clipboard")
async def clip_write(req: Request):
    body = await req.json()
    import tools as T
    return {"result": await T.clipboard_write(body.get("text", ""))}

# ---------- memory ----------
@app.get("/api/memory")
async def mem_load():
    import tools as T
    return {"result": await T.load_memory()}

@app.post("/api/memory")
async def mem_save(req: Request):
    body = await req.json()
    import tools as T
    return {"result": await T.save_memory(body.get("note", ""))}

# ---------- export ----------
@app.get("/api/sessions/{sid}/export")
async def export_session(sid):
    msgs = S.STORE.load(sid)
    if msgs is None:
        return JSONResponse({"error": "not found"}, status_code=404)
    lines = []
    for m in msgs:
        if m["role"] in ("user", "assistant"):
            lines.append(f"## {m['role'].upper()}\n{m['content']}\n")
    return {"markdown": "\n".join(lines)}
