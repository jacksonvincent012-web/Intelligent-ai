"""V-Mind Next — minimal, reliable prototype."""
from __future__ import annotations
import json, os, uuid, urllib.request, io
from pathlib import Path
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse, Response
from fastapi.staticfiles import StaticFiles
from openai import AsyncOpenAI
import agent as A
import storage as S

PORT = int(os.environ.get("V_MIND_PORT", "8010"))
AUTH_TOKEN = os.environ.get("V_MIND_AUTH_TOKEN", "")
CONFIG = Path.home() / ".v-mind" / "config.json"
REMOTE_BASE = os.environ.get("V_MIND_API_BASE", "https://openrouter.ai/api/v1")
OLLAMA_BASE = "http://127.0.0.1:11434/v1"


def _load_config():
    try:
        return json.loads(CONFIG.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_config(upd):
    cfg = _load_config(); cfg.update(upd)
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    CONFIG.write_text(json.dumps(cfg, indent=2), encoding="utf-8")


def _local_models():
    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=3) as r:
            d = json.loads(r.read())
        return [m["name"] for m in d.get("models", [])]
    except Exception:
        return []


@asynccontextmanager
async def lifespan(app):
    yield

app = FastAPI(lifespan=lifespan)


@app.middleware("http")
async def auth_middleware(request: Request, call_next):
    # Localhost is trusted (opt-in auth only guards non-local access).
    if AUTH_TOKEN and request.url.path.startswith("/api/") and request.url.path != "/api/health":
        client = request.client.host if request.client else ""
        if client not in ("127.0.0.1", "::1", "localhost"):
            tok = request.headers.get("authorization", "")
            if tok.lower().startswith("bearer "):
                tok = tok[7:]
            tok = tok or request.query_params.get("token", "")
            if tok != AUTH_TOKEN:
                return JSONResponse({"error": "unauthorized"}, status_code=401)
    return await call_next(request)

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
    ag = A.get_agent()
    return {"backend": ag.backend, "model": ag.model, "ollama": bool(_local_models()),
            "tools": len(__import__("tools").TOOLS)}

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

    # Auto-title brand-new sessions from the first user message.
    try:
        row = next((s for s in S.STORE.list() if s["id"] == sid), None)
        if row and row["name"] in ("New chat", ""):
            title = " ".join(msg.strip().split())[:40] or "New chat"
            S.STORE.rename(sid, title)
    except Exception:
        pass

    async def evgen():
        try:
            async for ev in A.get_agent().run_stream(msgs, fast=fast, mode=mode):
                yield json.dumps(ev) + "\n"
        finally:
            # Always persist, even if the client disconnects mid-stream.
            try:
                S.STORE.save(sid, msgs)
            except Exception:
                pass

    return StreamingResponse(evgen(), media_type="text/event-stream")

# ---------- settings / models ----------
@app.get("/api/models")
async def models():
    ag = A.get_agent()
    return {"model": ag.model, "backend": ag.backend,
            "local_models": _local_models(),
            "free_models": A.FALLBACKS + [A.FREE_DEFAULT]}

@app.post("/api/models")
async def set_model(req: Request):
    body = await req.json()
    m = (body.get("model") or "").strip()
    if not m:
        return JSONResponse({"ok": False, "error": "no model"}, status_code=400)
    ag = A.get_agent()
    if m in _local_models():
        ag.client = AsyncOpenAI(api_key="ollama", base_url=OLLAMA_BASE)
        ag.backend = "local"
    else:
        key = os.environ.get("V_MIND_API_KEY") or _load_config().get("api_key") or "sk-placeholder"
        ag.client = AsyncOpenAI(api_key=key, base_url=REMOTE_BASE)
        ag.backend = "remote"
    ag.model = m
    os.environ["V_MIND_MODEL"] = m
    _save_config({"model": m})
    return {"ok": True, "model": m, "backend": ag.backend}

@app.get("/api/settings")
async def get_settings():
    ag = A.get_agent()
    return {"model": ag.model, "temperature": 0.3, "backend": ag.backend,
            "humanize_output": bool(ag.humanize_output), "detect_ai_score": bool(ag.detect_ai_score),
            "privacy_mode": bool(_load_config().get("privacy_mode", False)),
            "privacy_fraction": float(_load_config().get("privacy_fraction") or 0.05)}

@app.post("/api/settings")
async def set_settings(req: Request):
    body = await req.json()
    ag = A.get_agent()
    if "humanize_output" in body:
        ag.humanize_output = bool(body["humanize_output"]); _save_config({"humanize_output": ag.humanize_output})
    if "detect_ai_score" in body:
        ag.detect_ai_score = bool(body["detect_ai_score"]); _save_config({"detect_ai_score": ag.detect_ai_score})
    if "privacy_mode" in body:
        _save_config({"privacy_mode": bool(body["privacy_mode"])})
    if "privacy_fraction" in body:
        try: _save_config({"privacy_fraction": max(0.01, min(1.0, float(body["privacy_fraction"])))})
        except Exception: pass
    if body.get("api_key"):
        key = body["api_key"]
        os.environ["V_MIND_API_KEY"] = key
        ag.client.api_key = key
        _save_config({"api_key": key})
    return {"ok": True, "settings": {"humanize_output": ag.humanize_output, "detect_ai_score": ag.detect_ai_score, "privacy_mode": bool(_load_config().get("privacy_mode", False)), "privacy_fraction": float(_load_config().get("privacy_fraction") or 0.05)}}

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

@app.post("/api/git/commit")
async def git_commit(req: Request):
    body = await req.json()
    message = (body.get("message") or "").strip()
    if not message:
        return JSONResponse({"error": "message required"}, status_code=400)
    import tools as T
    return {"result": await T.git_commit(body.get("path", "."), message)}

@app.post("/api/run")
async def run_command(req: Request):
    body = await req.json()
    cmd = (body.get("cmd") or "").strip()
    if not cmd:
        return JSONResponse({"error": "cmd required"}, status_code=400)
    import tools as T
    return {"result": await T.run_command(cmd, timeout=int(body.get("timeout", 60)))}

@app.post("/api/image/generate")
async def image_generate(req: Request):
    body = await req.json()
    import tools as T
    return {"result": await T.generate_image(body.get("prompt") or "", body.get("model") or None)}

@app.post("/api/humanize")
async def humanize(req: Request):
    body = await req.json()
    text = (body.get("text") or "").strip()
    target = int(body.get("target") or 5)
    if not text:
        return JSONResponse({"ok": False, "error": "No text provided"}, status_code=400)
    import privacy as P
    raw = P.estimate_ai_score(text)
    out, final = P.humanize_until(text, target=target)
    return {"ok": True, "text": out, "ai_score_raw": raw, "ai_score": final, "target": target}

@app.post("/api/whiteboard/create")
async def whiteboard_create(req: Request):
    body = await req.json()
    import tools as T
    return {"result": await T.create_whiteboard(body.get("title") or "Whiteboard", body.get("frames"))}

@app.get("/api/whiteboard/list")
async def whiteboard_list():
    import tools as T
    return {"result": await T.list_whiteboards()}

@app.get("/api/whiteboard/{wid}")
async def whiteboard_get(wid: str):
    import tools as T
    return {"result": await T.get_whiteboard(wid)}

@app.post("/api/whiteboard/{wid}")
async def whiteboard_update(wid: str, req: Request):
    body = await req.json()
    import tools as T
    return {"result": await T.update_whiteboard(wid, body.get("frames"))}

@app.delete("/api/whiteboard/{wid}")
async def whiteboard_delete(wid: str):
    import tools as T
    return {"result": await T.delete_whiteboard(wid)}

@app.get("/api/system")
async def system():
    import tools as T
    return {"result": await T.system_info()}

@app.get("/api/tunnel/status")
async def tunnel_status():
    import shutil, subprocess
    exe = shutil.which("cloudflared")
    running = False
    try:
        if os.name == "nt":
            r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq cloudflared.exe"], capture_output=True, text=True, timeout=10)
            running = "cloudflared.exe" in (r.stdout or "").lower()
        else:
            r = subprocess.run(["pgrep", "-f", "cloudflared"], capture_output=True, text=True, timeout=10)
            running = r.returncode == 0
    except Exception:
        pass
    return {"installed": bool(exe), "running": running, "path": exe or ""}

@app.post("/api/tts")
async def tts(req: Request):
    body = await req.json()
    text = (body.get("text") or "").strip()
    if not text:
        return JSONResponse({"error": "text required"}, status_code=400)
    try:
        import pyttsx3
        engine = pyttsx3.init()
        engine.say(text)
        engine.runAndWait()
        return {"ok": True}
    except Exception as e:
        return JSONResponse({"ok": False, "error": f"TTS unavailable: {e}"}, status_code=501)

@app.post("/api/stt")
async def stt(req: Request):
    # Best-effort: accepts {"text":"..."} fallback, or multipart/form audio file field "audio".
    ctype = (req.headers.get("content-type") or "").lower()
    if "multipart/form-data" in ctype:
        try:
            form = await req.form()
            up = form.get("audio") or form.get("file")
            if up is None:
                return JSONResponse({"ok": False, "error": "audio file required"}, status_code=400)
            data = await up.read()
            try:
                import speech_recognition as sr
                r = sr.Recognizer()
                with sr.AudioFile(io.BytesIO(data)) as source:
                    audio = r.record(source)
                text = r.recognize_google(audio)
                return {"ok": True, "text": text}
            except Exception as e:
                return JSONResponse({"ok": False, "error": f"STT unavailable: {e}"}, status_code=501)
        except Exception as e:
            return JSONResponse({"ok": False, "error": str(e)}, status_code=400)
    try:
        body = await req.json()
    except Exception:
        body = {}
    text = (body.get("text") or "").strip()
    if text:
        return {"ok": True, "text": text}
    return JSONResponse({"ok": False, "error": "STT unavailable: no speech engine configured"}, status_code=501)

@app.post("/api/vision")
async def vision(req: Request):
    # Vision/multimodal is intentionally unavailable in the free-only v-mind-next build.
    return JSONResponse({"ok": False, "error": "Vision/multimodal not available in this free-only build."}, status_code=501)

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

# ---------- knowledge ----------
@app.post("/api/knowledge/add")
async def knowledge_add(req: Request):
    ctype = (req.headers.get("content-type") or "").lower()
    source = ""
    if "multipart/form-data" in ctype:
        try:
            form = await req.form()
            up = form.get("file") or form.get("audio")
            if up is None:
                return JSONResponse({"error": "file required"}, status_code=400)
            raw = await up.read()
            text = raw.decode("utf-8", errors="replace")
            title = (form.get("title") or getattr(up, "filename", "") or "Untitled")
        except Exception as e:
            return JSONResponse({"error": str(e)}, status_code=400)
    else:
        body = await req.json()
        text = body.get("text") or ""
        title = body.get("title") or "Untitled"
        source = body.get("source") or ""
    import knowledge as K
    return {"result": await K.add_document(title, text, source if "multipart" not in ctype else "")}

@app.get("/api/knowledge/search")
async def knowledge_search(q: str = "", limit: int = 5):
    import knowledge as K
    return {"result": await K.search(q, limit)}

@app.get("/api/knowledge/semantic")
async def knowledge_semantic(q: str = "", limit: int = 5, source: str = ""):
    import semantic as SM
    if not q.strip():
        return JSONResponse({"error": "query required"}, status_code=400)
    hits = await SM.search(q, limit, source or None)
    return {"ok": True, "semantic_available": SM.available(),
            "hits": [{"id": rid, "score": round(score, 4)} for rid, score in hits]}

@app.get("/api/knowledge/list")
async def knowledge_list():
    import knowledge as K
    return {"result": await K.list_documents()}

@app.delete("/api/knowledge/{did}")
async def knowledge_delete(did: str):
    import knowledge as K
    return {"result": await K.delete_document(did)}

# ---------- memory ----------
@app.get("/api/memory")
async def mem_load():
    import tools as T
    return {"result": await T.load_memory()}

@app.post("/api/memory")
async def mem_save(req: Request):
    body = await req.json()
    import tools as T
    return {"result": await T.write_memory(body.get("note", ""))}

# ---------- export ----------
@app.get("/api/sessions/{sid}/export")
async def export_session(sid, download: bool = False):
    msgs = S.STORE.load(sid)
    if msgs is None:
        return JSONResponse({"error": "not found"}, status_code=404)
    lines = []
    for m in msgs:
        if m["role"] in ("user", "assistant"):
            lines.append(f"## {m['role'].upper()}\n{m['content']}\n")
    md = "\n".join(lines)
    if download:
        return Response(md, media_type="text/markdown",
                        headers={"Content-Disposition": f'attachment; filename="chat-{sid}.md"'})
    return {"markdown": md}
