"""Cached agent. Free models only. Fast first token. Modes + memory."""
from __future__ import annotations
import asyncio, json, os, pathlib
from openai import AsyncOpenAI
import tools as T
import privacy as P

FREE_DEFAULT = "minimax/minimax-m3.1-flash:free"
FALLBACKS = ["google/gemma-4-31b-it:free", "poolside/laguna-s-2.1:free", "recursive/flint-v1.0:free"]

SYSTEM = ("You are V-Mind, a concise, capable AI agent on the user's PC. "
          "Use tools when needed; read before editing; verify changes; never fabricate results. "
          "Be concise by default.")

MODES = {
    "ask": "", "code": "\nMode: CODE — write production code, run tests, verify.",
    "arch": "\nMode: ARCHITECT — plan first, then execute step by step, verify each.",
    "vibe": "\nMode: VIBE — creative, free-form, brainstorm.",
}

MAX_HISTORY = 24
MAX_TURNS = 8
DEFAULT_MAX_TOKENS = 1024
FAST_MAX_TOKENS = 512

def _trim(msgs, limit=MAX_HISTORY):
    """Keep the system prompt + the last `limit` non-system messages at a safe boundary."""
    sys = [m for m in msgs if m.get("role") == "system"]
    rest = [m for m in msgs if m.get("role") != "system"]
    if len(rest) <= limit:
        return list(msgs)
    rest = rest[-limit:]
    while rest and rest[0].get("role") == "tool":
        rest.pop(0)
    return sys + rest


class Agent:
    def __init__(self, backend="auto"):
        self.backend = backend
        try:
            cfg = json.loads((pathlib.Path.home() / ".v-mind" / "config.json").read_text(encoding="utf-8"))
        except Exception:
            cfg = {}
        self.model = os.environ.get("V_MIND_MODEL") or cfg.get("model") or FREE_DEFAULT
        key = cfg.get("api_key") or os.environ.get("V_MIND_API_KEY", "")
        base = os.environ.get("V_MIND_API_BASE", "https://openrouter.ai/api/v1")
        self.client = AsyncOpenAI(api_key=key or "sk-placeholder", base_url=base)
        self._disabled = False
        self.humanize_output = bool(cfg.get("humanize_output", False))
        self.detect_ai_score = bool(cfg.get("detect_ai_score", False))

    async def run_stream(self, messages, fast=False, mode="ask"):
        import pathlib as _p
        mem = ""
        try:
            mp = _p.Path.home() / ".v-mind-next" / "memory.md"
            if mp.exists(): mem = mp.read_text(encoding="utf-8")[:1500]
        except Exception: pass
        sys_text = SYSTEM + MODES.get(mode, "") + (("\n\nMemory:\n" + mem) if mem else "")
        # Inject relevant knowledge-base snippets into the system prompt.
        try:
            import knowledge as K
            latest = next((m.get("content") for m in reversed(messages) if m.get("role") == "user"), "")
            if latest:
                kb = await K.search(latest[:200], limit=3)
                if kb and not kb.startswith("(") and not kb.startswith("Error"):
                    sys_text += "\n\nRelevant knowledge:\n" + kb[:3000]
        except Exception:
            pass
        work = _trim([m for m in messages])
        if not work or work[0].get("role") != "system":
            work = [{"role": "system", "content": sys_text}] + work
        else:
            work[0] = {"role": "system", "content": sys_text}
        # Privacy mode: redact the latest user message before it leaves the machine.
        try:
            cfgp = json.loads((pathlib.Path.home() / ".v-mind" / "config.json").read_text(encoding="utf-8"))
        except Exception:
            cfgp = {}
        if cfgp.get("privacy_mode"):
            frac = float(cfgp.get("privacy_fraction") or 0.05)
            for m in reversed(work):
                if m.get("role") == "user" and isinstance(m.get("content"), str):
                    m["content"] = P.redact_to_fraction(m["content"], frac)
                    break
        user_text = next((m["content"] for m in reversed(work) if m["role"] == "user"), "")
        tools = T.OPENAI_TOOLS if not self._disabled else None
        max_tokens = FAST_MAX_TOKENS if fast else DEFAULT_MAX_TOKENS
        candidates = [self.model] + [m for m in FALLBACKS if m != self.model]
        used = set()
        model = candidates[0]
        turn = 0
        while turn < 8:
            try:
                stream = await self.client.chat.completions.create(
                    model=model, messages=work, tools=tools, max_tokens=max_tokens,
                    temperature=0.3, stream=True, timeout=120,
                )
                full = ""
                tc_acc = {}
                async for chunk in stream:
                    if not getattr(chunk, "choices", None):
                        continue
                    d = chunk.choices[0].delta
                    if d.content:
                        full += d.content
                        yield {"type": "token", "content": d.content}
                    if d.tool_calls:
                        for tc in d.tool_calls:
                            i = tc.index
                            if i not in tc_acc:
                                tc_acc[i] = {"id": tc.id or "", "function": {"name": "", "arguments": ""}}
                            if tc.id: tc_acc[i]["id"] = tc.id
                            if tc.function:
                                if tc.function.name: tc_acc[i]["function"]["name"] = tc.function.name
                                if tc.function.arguments: tc_acc[i]["function"]["arguments"] += tc.function.arguments
                if not tc_acc:
                    if not full.strip():
                        nxt = next((m for m in candidates if m not in used and m != model), None)
                        if nxt:
                            used.add(model); model = nxt
                            yield {"type": "notice", "content": f"⚠ empty — trying {nxt.split('/')[-1]}"}
                            continue
                        full = "⚠ Empty response."
                    content = full
                    ai_score_raw = None
                    ai_score = None
                    if self.humanize_output and full.strip():
                        human, final = P.humanize_until(full, target=5)
                        content = human
                        if self.detect_ai_score:
                            ai_score_raw = P.estimate_ai_score(full)
                            ai_score = final
                    work.append({"role": "assistant", "content": content})
                    done_ev = {"type": "done", "content": content}
                    if ai_score_raw is not None:
                        done_ev["ai_score_raw"] = ai_score_raw
                    if ai_score is not None:
                        done_ev["ai_score"] = ai_score
                    yield done_ev
                    messages.append({"role": "assistant", "content": content})
                    return
                raw = [{"id": tc_acc[i]["id"], "type": "function", "function": tc_acc[i]["function"]} for i in sorted(tc_acc)]
                work.append({"role": "assistant", "content": full, "tool_calls": raw})
                for i in sorted(tc_acc):
                    tc = tc_acc[i]
                    try:
                        args = json.loads(tc["function"]["arguments"])
                    except Exception:
                        args = {}
                    fn = T.TOOLS.get(tc["function"]["name"])
                    result = await fn.fn(**args) if fn else f"Unknown tool {tc['function']['name']}"
                    result = str(result)[:4000]
                    yield {"type": "tool_call", "name": tc["function"]["name"], "args": args}
                    yield {"type": "tool_result", "name": tc["function"]["name"], "result": result}
                    work.append({"role": "tool", "tool_call_id": tc["id"], "content": result})
                turn += 1
            except Exception as e:
                err = str(e).lower()
                if tools and ("tool" in err or "function" in err) and not self._disabled:
                    self._disabled = True
                    tools = None
                    continue
                nxt = next((m for m in candidates if m not in used and m != model), None)
                if nxt:
                    used.add(model); model = nxt
                    yield {"type": "notice", "content": f"⚠ failed — trying {nxt.split('/')[-1]}"}
                    continue
                yield {"type": "token", "content": f"Error: {e}"}
                yield {"type": "done", "content": f"Error: {e}"}
                return
        yield {"type": "done", "content": "Max turns reached."}

_AGENT = None
def get_agent():
    global _AGENT
    if _AGENT is None:
        _AGENT = Agent()
    return _AGENT
