# V-Mind: what was fixed and how to run it

This file records the reliability pass done on the local app. The goal was not new
features: it was to make the existing app answer reliably, start on one port, and
fail with a readable message instead of hanging or returning an empty reply.

---

## Quick start (Windows)

```powershell
# Health check / server only
python run_server.py --no-open          # http://127.0.0.1:8001

# Normal desktop launch (starts server + Edge app window)
.\V-Mind.bat
```

- Canonical port: **8001**. Every launcher (`V-Mind.bat`, `run_server.py`, tray app,
  desktop app, PowerShell helpers) now uses it via `V_MIND_PORT`, so a stale script
  cannot silently point at a different port.
- `V-Mind.bat` checks dependencies, starts the server detached, waits for
  `/api/health`, then opens the window (falls back to the default browser).
- If the server is already running, `run_server.py` reuses it instead of
  crashing on a bound port.

---

## The real problems that were fixed

### 1. Every browser POST returned 401

The server had mixed up the **model-provider key** with **app authentication**.
If `V_MIND_API_KEY` was set, the middleware demanded it as a bearer token for
every request, but the browser never sent it.

- Auth is now opt-in via `V_MIND_AUTH_TOKEN`.
- Localhost is always trusted.
- If no token is configured, the app is open on localhost and no header is needed.

### 2. Every request rebuilt a 296-tool agent (5-70 s)

`Agent(...)` loaded ~40 imports, probed the network, and registered all tools per
request.

- Agents are cached per backend (`get_agent` / `reset_agents`).
- Settings changes (key, provider, model) invalidate the cache.
- Warm remote `/api/chat/stream` is now ~1.5-3 s end to end.

### 3. A 13.8 KB system prompt made local models unusable

The prompt alone was thousands of tokens, so a CPU-only 7B model spent 1-4
minutes before writing anything.

- Replaced with a focused prompt of roughly 1 KB.
- Local `max_tokens` capped at 1024 and tool count at 8.
- Local models without the `tools` capability automatically run tool-free.

### 4. The default free model often returned `None`

`cohere/north-mini-code:free` frequently produced an empty completion, which
surfaced as a blank answer.

- Default remote model is now `minimax/minimax-m3.1-flash:free`.
- Empty responses and provider errors rotate through a fallback list instead of
  returning nothing.
- Streaming chunks without `choices` are guarded instead of crashing.
- Keys are validated once against `/key`; an invalid environment key falls back
  to the key in `~/.v-mind/config.json`.

### 5. Other silent bugs

- Memory auto-save never ran; it does now.
- Memory injection mutated the shared system message across turns.
- `_trim_context` could leave an orphan tool message and trigger HTTP 400.
- WebSocket path raised `NameError` on the `info` event and ignored the selected
  backend.
- Upload cleanup used the wrong directory.
- Settings restore overwrote an explicitly exported environment key.
- Tray app pointed at a missing `favicon.ico`.
- Frontend did not check non-OK HTTP responses, so failures looked like an empty
  stream; it now shows the error text.
- Frontend timeouts raised to 240 s (stream) / 300 s (WebSocket).

---

## How model selection works

| Selection | Behavior |
| --- | --- |
| `auto` (default) | Remote if a valid key exists, otherwise local Ollama |
| `remote` | OpenRouter; rotates through `fallback_models` on empty/error |
| `local` | Ollama via the OpenAI-compatible endpoint |

Config lives in `~/.v-mind/config.json`. Relevant keys:

```json
{
  "model": "minimax/minimax-m3.1-flash:free",
  "local_model": "qwen2.5:latest",
  "fallback_models": ["..."],
  "tool_timeout": 90,
  "local_max_tokens": 1024,
  "request_timeout": 240
}
```

Environment overrides: `V_MIND_API_KEY`, `V_MIND_PORT`, `V_MIND_HOST`,
`V_MIND_AUTH_TOKEN`, `V_MIND_DATA_DIR`.

Tool results are capped at 16 KB and each tool call has a 90 s timeout, so one
bad tool cannot hang the whole turn.

---

## API surface used by the UI

| Endpoint | Purpose |
| --- | --- |
| `GET /api/health` | readiness, pid, port, data dir |
| `GET /api/status` | online, Ollama models, active backend, model, tool count |
| `POST /api/chat/stream` | SSE chat (`message`, `session_id`, `backend`, `use_tools`) |
| `WS /ws/chat` | streaming chat over WebSocket |
| `GET /api/sessions` | list stored sessions |
| `GET /api/sessions/{id}` | session messages |
| `DELETE /api/sessions/{id}` | delete a session |
| `POST /api/settings` | key, provider, model, Ollama model |

The database is `~/.v-mind/v-mind.db`. Older databases next to the app are
migrated once, including `-wal` / `-shm` files.

---

## Verification

```powershell
python -m pytest -q          # 105 passed, 4 skipped
node --check v_mind/static/app.js
```

Manual smoke test (server running):

```powershell
Invoke-RestMethod http://127.0.0.1:8001/api/health
Invoke-RestMethod http://127.0.0.1:8001/api/status
```

Latest results on this machine:

- remote stream: **1.5 s**, reply `OK`
- tool loop: bash tool called, then final answer
- WebSocket: `done PONG`
- local warm: **0.9 s**; cold model load: **~120 s** (see below)

---

## Known gaps (deliberately not hidden)

1. **Local mode is CPU-only here.** Ollama reports `size_vram: 0`, so loading the
   7.6B `qwen2.5` model takes ~120 s after it has been unloaded (Ollama's default
   5-minute keep-alive). Subsequent replies are ~1 s. Use remote (the default) or
   a smaller local model unless you have a GPU.
2. **Server sessions are not wired into the sidebar.** `/api/sessions` works, but
   the UI still keeps its chat list client-side. Server-side history is therefore
   durable but not browsable in the app yet.
3. **296 tools is still very broad.** Dynamic selection narrows the list by
   category and query, but it is worth pruning unused tools over time.
4. **`applyEdit` flow is incomplete.** Edits are applied through tools, but the
   diff-review UI is not a full accept/reject workflow.
5. **Free-tier model latency/availability varies.** Fallbacks reduce but cannot
   remove upstream outages.

None of these block normal chat use; items 1-2 are the next candidates if the app
gets regular use.

## Free-models-only

All model references are now free models only:
- `git_tools` commit-message generation uses `settings.model` (free) instead of `gpt-4o-mini`.
- `vision` image analysis uses `settings.model` instead of `openai/gpt-4o-mini`.
- `generate_image` no longer calls the paid DALL·E endpoint; it uses the free
  Pollinations.ai fallback.
- `/api/models/online` already filters the OpenRouter catalog to `:free` only.
