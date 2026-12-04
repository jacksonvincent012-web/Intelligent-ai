"""Lightweight smoke tests for v-mind-next. Run: python -m unittest test_smoke -v"""
import asyncio, sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import tools as T
import agent as A


class ToolTests(unittest.TestCase):
    def test_blocks_destructive(self):
        out = asyncio.run(T.run_command("rm -rf /"))
        self.assertIn("blocked", out.lower())

    def test_edit_file(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "a.txt"
            p.write_text("hello world", encoding="utf-8")
            out = asyncio.run(T.edit_file(str(p), "world", "there"))
            self.assertIn("Edited", out)
            self.assertEqual(p.read_text(encoding="utf-8"), "hello there")

    def test_git_commit_requires_message(self):
        out = asyncio.run(T.git_commit(".", ""))
        self.assertIn("message required", out)

    def test_blocked_writes_audit_log(self):
        import pathlib as pl
        logp = pl.Path.home() / ".v-mind-next" / "blocked.log"
        out = asyncio.run(T.run_command("shutdown"))
        self.assertIn("blocked", out.lower())
        self.assertTrue(logp.exists())
        self.assertIn("BLOCKED", logp.read_text(errors="ignore"))

    def test_whiteboard_lifecycle(self):
        cid = asyncio.run(T.create_whiteboard("Test WB", [{"type": "frame", "data": "hello"}]))
        self.assertIn("Created whiteboard wb_", str(cid))
        wid = str(cid).replace("Created whiteboard ", "").strip()
        got = asyncio.run(T.get_whiteboard(wid))
        self.assertIn("Test WB", got)


class AgentTests(unittest.TestCase):
    def test_trim_keeps_system_and_tail(self):
        msgs = [{"role": "system", "content": "s"}] + [
            {"role": "user", "content": str(i)} for i in range(50)
        ]
        trimmed = A._trim(msgs, 10)
        self.assertEqual(trimmed[0]["role"], "system")
        self.assertEqual(len(trimmed), 11)
        self.assertEqual(trimmed[-1]["content"], "49")

    def test_trim_short_is_noop(self):
        msgs = [{"role": "system", "content": "s"}, {"role": "user", "content": "hi"}]
        self.assertEqual(A._trim(msgs, 10), msgs)


if __name__ == "__main__":
    unittest.main()
