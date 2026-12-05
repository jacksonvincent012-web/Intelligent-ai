"""Curated tool set — broad but bounded. ~24 tools, not 296."""
from __future__ import annotations
import os, subprocess, json, pathlib, httpx, re, shutil, datetime, uuid

MAX_READ_CHARS = 30000
MAX_TOOL_RESULT_CHARS = 4000
MAX_CMD_OUTPUT_CHARS = 5000
DEFAULT_TIMEOUT = 60
MAX_LISTED_ENTRIES = 100
MAX_TREE_ENTRIES = 300
MAX_HIT_LINES = 120
MAX_WEB_HITS = 6
MAX_BLOCKED_CMD_CHARS = 200
MAX_FETCH_CHARS = 30000
MAX_FETCH_TEXT_CHARS = 30000
MAX_PROC_LINES = 40
MAX_SNIPPET_CHARS = 200
from dataclasses import dataclass

@dataclass
class Tool:
    name: str; description: str; parameters: dict; fn: object

TOOLS: dict[str, Tool] = {}

def register(name, desc, params, fn):
    TOOLS[name] = Tool(name, desc, params, fn)

# ---------- files ----------
async def read_file(path):
    try:
        p = pathlib.Path(path).expanduser()
        data = p.read_bytes()
        try: return data.decode("utf-8")[:MAX_READ_CHARS]
        except UnicodeDecodeError: return f"[binary file, {len(data)} bytes]"
    except Exception as e: return f"Error: {e}"

async def write_file(path, content):
    try:
        p = pathlib.Path(path).expanduser(); p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        return f"Wrote {len(content)} chars to {p}"
    except Exception as e: return f"Error: {e}"

async def edit_file(path, old, new):
    try:
        p = pathlib.Path(path).expanduser(); t = p.read_text(encoding="utf-8")
        if old not in t: return "Error: old text not found"
        p.write_text(t.replace(old, new, 1), encoding="utf-8")
        return f"Edited {p}"
    except Exception as e: return f"Error: {e}"

async def list_dir(path="."):
    try:
        p = pathlib.Path(path).expanduser()
        items = sorted(p.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower()))
        return "\n".join(("📁 " if i.is_dir() else "📄 ") + i.name for i in items[:MAX_LISTED_ENTRIES]) or "(empty)"
    except Exception as e: return f"Error: {e}"

async def file_tree(path=".", depth=3):
    try:
        p = pathlib.Path(path).expanduser()
        out = []
        def walk(d, pref, lvl):
            if lvl > depth: return
            try:
                for i in sorted(d.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower())):
                    if i.name.startswith((".", "__pycache__")): continue
                    out.append(pref + ("📁 " if i.is_dir() else "📄 ") + i.name)
                    if i.is_dir(): walk(i, pref + "  ", lvl + 1)
            except PermissionError: pass
        walk(p, "", 0)
        return "\n".join(out[:MAX_TREE_ENTRIES]) or "(empty)"
    except Exception as e: return f"Error: {e}"

async def search_files(path, pattern, glob="**/*"):
    try:
        p = pathlib.Path(path).expanduser()
        hits = []
        for f in p.glob(glob):
            if not f.is_file(): continue
            try:
                for i, line in enumerate(f.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
                    if re.search(pattern, line):
                        hits.append(f"{f}:{i}: {line.strip()[:MAX_HIT_LINES]}")
                        if len(hits) >= 40: break
            except Exception: pass
            if len(hits) >= 40: break
        return "\n".join(hits) or "No matches"
    except Exception as e: return f"Error: {e}"

async def delete_file(path, confirm=False):
    try:
        p = pathlib.Path(path).expanduser()
        if not confirm:
            return "Error: destructive delete requires user confirmation."
        if p.is_dir(): shutil.rmtree(p)
        else: p.unlink()
        return f"Deleted {p}"
    except Exception as e: return f"Error: {e}"

# ---------- shell ----------
# Hardened destructive-command blocklist (broad, word-bounded).
_DANGEROUS_RE2 = __import__("re").compile(
    r"\brm\s+-rf\b|\brm\s+-rf\s+/\s*$|\brm\s+-rf\s+/\*|\bshred\s+-u\b|"
    r"\bmkfs\b|\bdd\b|"
    r"\bformat\s+[a-zA-Z]:|\breg\s+delete\b|\bbcdedit\b|"
    r"\bshutdown\b|\bpoweroff\b|\breboot\b|"
    r"\bdel\s+/f\b|"
    r"\btakeown\b|\bicacls\b|"
    r"\bgit\s+push\s+(?:--force|-f)\b|"
    r"\bgit\s+reset\s+--hard\b|"
    r"\bgit\s+clean\b",
    __import__("re").IGNORECASE,
)

_BLOCKED_LOG = pathlib.Path.home() / ".v-mind-next" / "blocked.log"

async def run_command(cmd, timeout=DEFAULT_TIMEOUT):
    if _DANGEROUS_RE2.search(cmd or ""):
        try:
            _BLOCKED_LOG.parent.mkdir(parents=True, exist_ok=True)
            with _BLOCKED_LOG.open("a", encoding="utf-8") as f:
                f.write(datetime.datetime.now().isoformat() + " BLOCKED " + (cmd or "")[:200] + "\n")
        except Exception:
            pass
        return "ERROR: blocked potentially destructive command."
    try:
        r = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout)
        out = (r.stdout or "") + (r.stderr or "")
        return (out[:MAX_CMD_OUTPUT_CHARS] or "(no output)") + (f"\n[exit {r.returncode}]" if r.returncode else "")
    except subprocess.TimeoutExpired: return f"Error: timed out ({timeout}s)"
    except Exception as e: return f"Error: {e}"

# ---------- git ----------
async def git_status(path="."):
    return await run_command(f"git -C {path} status --short --branch")

async def git_diff(path=".", staged=False):
    flag = "--cached" if staged else ""
    return await run_command(f"git -C {path} diff {flag}")

async def git_log(path=".", n=10):
    return await run_command(f"git -C {path} log --oneline -n {n}")

async def git_commit(path=".", message=""):
    if not message: return "Error: message required"
    try:
        # Stage only tracked changes (-u) so large/untracked files are never swept in.
        subprocess.run(["git", "-C", path, "add", "-u"], capture_output=True, text=True, timeout=60)
        r = subprocess.run(["git", "-C", path, "commit", "-m", message], capture_output=True, text=True, timeout=60)
        out = (r.stdout or "") + (r.stderr or "")
        return (out.strip()[:MAX_CMD_OUTPUT_CHARS] or "(no output)") + (f"\n[exit {r.returncode}]" if r.returncode else "")
    except subprocess.TimeoutExpired:
        return "Error: git commit timed out"
    except Exception as e: return f"Error: {e}"

# ---------- web ----------
async def web_search(query):
    try:
        async with httpx.AsyncClient(timeout=15, headers={"User-Agent":"Mozilla/5.0"}) as c:
            r = await c.get("https://duckduckgo.com/html/", params={"q": query})
        hits = re.findall(r'class="result__snippet"[^>]*>(.*?)</a>', r.text, re.S)
        return "\n".join(re.sub(r"<[^>]+>", "", h).strip()[:MAX_SNIPPET_CHARS] for h in hits[:MAX_WEB_HITS]) or "No results"
    except Exception as e: return f"Error: {e}"

async def fetch_url(url):
    try:
        async with httpx.AsyncClient(timeout=20, headers={"User-Agent":"Mozilla/5.0"}, follow_redirects=True) as c:
            r = await c.get(url)
        text = r.text
        if len(text) > MAX_FETCH_CHARS:
            text = text[:MAX_FETCH_CHARS]
        # strip tags roughly
        text = re.sub(r"<script.*?</script>", "", text, flags=re.S)
        text = re.sub(r"<style.*?</style>", "", text, flags=re.S)
        text = re.sub(r"<[^>]+>", " ", text)
        return re.sub(r"\s+", " ", text).strip()[:MAX_FETCH_TEXT_CHARS]
    except Exception as e: return f"Error: {e}"

# ---------- system ----------
async def system_info():
    import platform
    return f"OS: {platform.system()} {platform.release()}\nMachine: {platform.machine()}\nPython: {platform.python_version()}\nCWD: {os.getcwd()}"

async def list_processes(filter=""):
    try:
        if os.name == "nt":
            r = await run_command("tasklist /FO CSV /NH")
        else:
            r = await run_command("ps aux")
        if filter:
            lines = [l for l in r.splitlines() if filter.lower() in l.lower()]
            return "\n".join(lines[:MAX_PROC_LINES]) or "No matches"
        return "\n".join(r.splitlines()[:MAX_PROC_LINES])
    except Exception as e: return f"Error: {e}"

async def clipboard_read():
    try:
        if os.name == "nt":
            r = subprocess.run(["powershell", "-c", "Get-Clipboard"], capture_output=True, text=True, timeout=10)
            return r.stdout or "(empty)"
        return "Clipboard read not supported on this OS"
    except Exception as e: return f"Error: {e}"

async def clipboard_write(text):
    try:
        if os.name == "nt":
            env = {**os.environ, "VM_CLIP_TEXT": text}
            subprocess.run(
                ["powershell", "-NoProfile", "-Command", "Set-Clipboard -Value $env:VM_CLIP_TEXT"],
                timeout=10, env=env,
            )
            return "Copied to clipboard"
        return "Not supported"
    except Exception as e: return f"Error: {e}"

# ---------- memory ----------
_MEM = pathlib.Path.home() / ".v-mind-next" / "memory.md"
async def save_memory(note):
    try:
        _MEM.parent.mkdir(parents=True, exist_ok=True)
        with _MEM.open("a", encoding="utf-8") as f: f.write(note.strip() + "\n")
        return "Saved to memory"
    except Exception as e: return f"Error: {e}"

async def load_memory():
    try:
        return _MEM.read_text(encoding="utf-8") if _MEM.exists() else "(empty)"
    except Exception as e: return f"Error: {e}"

async def write_memory(text):
    try:
        _MEM.parent.mkdir(parents=True, exist_ok=True)
        body = (text or "").strip()
        _MEM.write_text(body + ("\n" if body else ""), encoding="utf-8")
        return "Memory saved"
    except Exception as e: return f"Error: {e}"

IMAGE_GEN_BASE = os.environ.get("V_MIND_IMAGE_BASE", "https://openrouter.ai/api/v1")
IMAGE_GEN_MODEL = os.environ.get("V_MIND_IMAGE_MODEL", "bytedance-seed/seedream-4.5")

async def generate_image(prompt, model=None):
    try:
        if not (prompt or "").strip():
            return "Error: prompt required"
        async with httpx.AsyncClient(timeout=90, headers={"User-Agent":"Mozilla/5.0"}) as c:
            r = await c.post(f"{IMAGE_GEN_BASE}/images", json={"model": model or IMAGE_GEN_MODEL, "prompt": prompt.strip()})
        if r.status_code != 200:
            return f"Error: image generation failed ({r.status_code}) " + str(r.json().get("error") or r.text[:300])
        data = r.json() or {}
        img = data.get("data") or [{}]
        if isinstance(img, list) and img:
            img = img[0]
        url = img.get("url") or data.get("url") or ""
        b64 = img.get("b64_json") or ""
        if b64:
            return f"Image generated (b64_json, {len(b64)} chars): data:image/png;base64,{b64}"
        if url:
            return f"Image generated: {url}"
        return "Error: no image returned"
    except Exception as e: return f"Error: {e}"

# ---------- whiteboard ----------
_WB_FILE = pathlib.Path.home() / ".v-mind-next" / "whiteboards.json"

def _load_whiteboards():
    try:
        return json.loads(_WB_FILE.read_text(encoding="utf-8")) if _WB_FILE.exists() else []
    except Exception:
        return []

async def create_whiteboard(title, frames=None):
    wbs = _load_whiteboards()
    wb = {"id": "wb_" + uuid.uuid4().hex[:8], "title": (title or "Whiteboard").strip()[:80], "frames": frames or []}
    wbs.append(wb)
    _WB_FILE.write_text(json.dumps(wbs, indent=2), encoding="utf-8")
    return f"Created whiteboard {wb['id']}"

async def list_whiteboards():
    wbs = _load_whiteboards()
    return "\n".join(f"{w.get('id')}  {w.get('title', '')}  frames={len(w.get('frames') or [])}" for w in wbs) or "(empty)"

async def get_whiteboard(wid):
    for w in _load_whiteboards():
        if w.get("id") == wid: return json.dumps(w, indent=2)
    return f"Error: whiteboard {wid} not found"

async def update_whiteboard(wid, frames):
    wbs = _load_whiteboards()
    for w in wbs:
        if w.get("id") == wid:
            w["frames"] = frames or []
            _WB_FILE.write_text(json.dumps(wbs, indent=2), encoding="utf-8")
            return f"Updated whiteboard {wid}"
    return f"Error: whiteboard {wid} not found"

async def delete_whiteboard(wid):
    wbs = _load_whiteboards()
    new = [w for w in wbs if w.get("id") != wid]
    if len(new) == len(wbs):
        return f"Error: whiteboard {wid} not found"
    _WB_FILE.write_text(json.dumps(new, indent=2), encoding="utf-8")
    return f"Deleted whiteboard {wid}"

# ---------- register ----------
register("read_file", "Read a file's contents", {"type":"object","properties":{"path":{"type":"string"}},"required":["path"]}, read_file)
register("write_file", "Write/overwrite a file", {"type":"object","properties":{"path":{"type":"string"},"content":{"type":"string"}},"required":["path","content"]}, write_file)
register("edit_file", "Replace first occurrence of old text with new", {"type":"object","properties":{"path":{"type":"string"},"old":{"type":"string"},"new":{"type":"string"}},"required":["path","old","new"]}, edit_file)
register("list_dir", "List directory contents", {"type":"object","properties":{"path":{"type":"string"}}}, list_dir)
register("file_tree", "Show directory tree", {"type":"object","properties":{"path":{"type":"string"},"depth":{"type":"integer"}}}, file_tree)
register("search_files", "Regex search across files", {"type":"object","properties":{"path":{"type":"string"},"pattern":{"type":"string"},"glob":{"type":"string"}},"required":["path","pattern"]}, search_files)
register("delete_file", "Delete a file or folder (requires user confirmation)", {"type":"object","properties":{"path":{"type":"string"},"confirm":{"type":"boolean"}},"required":["path","confirm"]}, delete_file)
register("run_command", "Run a shell command (60s timeout)", {"type":"object","properties":{"cmd":{"type":"string"},"timeout":{"type":"integer"}},"required":["cmd"]}, run_command)
register("git_status", "Git status", {"type":"object","properties":{"path":{"type":"string"}}}, git_status)
register("git_diff", "Git diff", {"type":"object","properties":{"path":{"type":"string"},"staged":{"type":"boolean"}}}, git_diff)
register("git_log", "Git log", {"type":"object","properties":{"path":{"type":"string"},"n":{"type":"integer"}}}, git_log)
register("git_commit", "Git commit all changes", {"type":"object","properties":{"path":{"type":"string"},"message":{"type":"string"}},"required":["message"]}, git_commit)
register("web_search", "Search the web", {"type":"object","properties":{"query":{"type":"string"}},"required":["query"]}, web_search)
register("fetch_url", "Fetch a URL's text", {"type":"object","properties":{"url":{"type":"string"}},"required":["url"]}, fetch_url)
register("system_info", "OS/Python info", {"type":"object","properties":{}}, system_info)
register("list_processes", "List processes", {"type":"object","properties":{"filter":{"type":"string"}}}, list_processes)
register("clipboard_read", "Read clipboard", {"type":"object","properties":{}}, clipboard_read)
register("clipboard_write", "Write to clipboard", {"type":"object","properties":{"text":{"type":"string"}},"required":["text"]}, clipboard_write)
register("save_memory", "Save a note to long-term memory", {"type":"object","properties":{"note":{"type":"string"}},"required":["note"]}, save_memory)
register("load_memory", "Load long-term memory", {"type":"object","properties":{}}, load_memory)

async def kb_search(query, limit=5):
    import knowledge as K
    return await K.search(query, limit)

async def kb_list():
    import knowledge as K
    return await K.list_documents()

async def kb_semantic(query, limit=5, source=""):
    import semantic as SM
    hits = await SM.search(query, limit, source or None)
    if not hits:
        return "(no semantic hits — embeddings unavailable or no vectors indexed)"
    return "\n".join(f"{rid}  score={score:.3f}" for rid, score in hits)

register("generate_image", "Generate an image from a text prompt", {"type":"object","properties":{"prompt":{"type":"string"},"model":{"type":"string"}},"required":["prompt"]}, generate_image)
register("kb_search", "Search the local knowledge base", {"type":"object","properties":{"query":{"type":"string"},"limit":{"type":"integer"}},"required":["query"]}, kb_search)
register("kb_list", "List knowledge base documents", {"type":"object","properties":{}}, kb_list)
register("kb_semantic", "Semantic search over knowledge base (embeddings)", {"type":"object","properties":{"query":{"type":"string"},"limit":{"type":"integer"},"source":{"type":"string"}},"required":["query"]}, kb_semantic)
register("create_whiteboard", "Create a whiteboard", {"type":"object","properties":{"title":{"type":"string"},"frames":{"type":"array","items":{"type":"object"}}},"required":["title"]}, create_whiteboard)
register("list_whiteboards", "List whiteboards", {"type":"object","properties":{}}, list_whiteboards)
register("get_whiteboard", "Get a whiteboard", {"type":"object","properties":{"wid":{"type":"string"}},"required":["wid"]}, get_whiteboard)
register("update_whiteboard", "Update a whiteboard", {"type":"object","properties":{"wid":{"type":"string"},"frames":{"type":"array","items":{"type":"object"}}},"required":["wid"]}, update_whiteboard)
register("delete_whiteboard", "Delete a whiteboard", {"type":"object","properties":{"wid":{"type":"string"}},"required":["wid"]}, delete_whiteboard)

OPENAI_TOOLS = [{"type":"function","function":{"name":t.name,"description":t.description,"parameters":t.parameters}} for t in TOOLS.values()]
