# V-Mind Next — Design Blueprint ("the best version")

This is the north-star prototype: a small, reliable, fast AI desktop agent.
It keeps the lessons from the V-Mind reform pass and drops the things that
made it fragile.

## Core principles
1. **Reliability over features.** One port, one agent, one DB. No silent 401s.
2. **Fast first token.** Cached agent, short prompt, free model default, fallback chain.
3. **Curated tools.** 6 high-value tools, not 296. Dynamic selection by query.
4. **Server is the source of truth.** Sessions persist; sidebar reads from server.
5. **Free-only.** No paid models anywhere.
6. **Graceful degradation.** Remote → local Ollama → clear error message.
7. **Safe by default.** Timeouts, truncation, confirmation for destructive ops.

## Architecture
```
┌────────────┐   SSE    ┌─────────────────────────────┐
│  Browser   │◄────────►│  FastAPI (single port)      │
│  (vanilla) │          │  ├─ agent (cached)          │
└────────────┘          │  ├─ tools (curated)         │
                        │  ├─ storage (SQLite)        │
                        │  └─ providers (OpenRouter,  │
                        │     Ollama)                 │
                        └─────────────────────────────┘
```

## Agent loop
- Trim context to last N turns (avoid huge prompts).
- Inject memory only if relevant (copy, never mutate shared system msg).
- Tool calls: validate args, 60s timeout, truncate results to 4KB.
- Empty response / provider error → rotate through free fallback list.
- Persist assistant reply to storage after stream completes.

## UX
- Sidebar lists server sessions; click loads history.
- New/Rename/Delete wired to server.
- Neutral placeholder; model badge reflects real backend.
- Notices for fallbacks; tool calls shown inline.
- Keyboard: Enter to send, Shift+Enter newline.

## Safety
- Localhost trusted; remote auth via V_MIND_AUTH_TOKEN (opt-in).
- Blocked dangerous shell patterns; ask_user before destructive actions.
- Tool results capped; commands time out.

## Extensibility
- Tools are registered functions with JSON schemas — add a file to `tools.py`.
- Providers are OpenAI-compatible (swap base_url).
- Storage is a single SQLite file, easy to back up.

## Feature set (current)
- 24 curated tools: files (read/write/edit/tree/search/delete), shell, git (status/diff/log/commit),
  web (search/fetch), system (info/processes/clipboard), memory (save/load).
- Views: Chat, Files, Git, Terminal, System, Settings.
- Modes: Ask / Code / Architect / Vibe (changes system prompt).
- Server-side sessions with sidebar (new/rename/delete/load history).
- Model picker + API key + memory editor + export chat (Settings).
- Context token counter, fallback notices, inline tool calls.

## What's deliberately NOT here (vs old V-Mind)
- 296 tools (curated subset instead), applyEdit diff-review (future), image generation (paid).

## Run
```
python run.py   # http://127.0.0.1:8010
```
Requires: fastapi, uvicorn, openai, httpx. Set V_MIND_API_KEY for remote.
```
