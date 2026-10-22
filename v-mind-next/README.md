# V-Mind Next — Prototype

A lean, reliable rebuild of V-Mind AI. See [DESIGN.md](DESIGN.md) for the
architecture and rationale.

## Run
```powershell
cd v-mind-next
pip install -r requirements.txt
python run.py          # http://127.0.0.1:8010
```

Set `V_MIND_API_KEY` (OpenRouter) for the remote backend; otherwise it falls
back to local Ollama. Free models only.

## What's different from V-Mind
- 6 curated tools instead of 296
- ~1KB system prompt instead of 13.8KB
- Server-side sessions wired into the sidebar
- Cached agent, 60s tool timeouts, 4KB result caps
- Free models only (no gpt-4o / DALL-E)
- Single port, no auth confusion
