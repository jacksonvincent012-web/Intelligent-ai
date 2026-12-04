"""Smoke tests for the V-Mind Next FastAPI layer. Run: python -m unittest test_server -v"""
from __future__ import annotations

import unittest

from fastapi.testclient import TestClient

import server


class ServerTests(unittest.TestCase):
    client = TestClient(server.app)

    def test_health(self):
        r = self.client.get("/api/health")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["ok"])

    def test_session_crud(self):
        r = self.client.post("/api/sessions", json={"id": "smoke-t1", "name": "Smoke"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["id"], "smoke-t1")
        r = self.client.get("/api/sessions/smoke-t1")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["messages"], [])
        r = self.client.post("/api/sessions/smoke-t1/rename", json={"name": "Smoke2"})
        self.assertEqual(r.status_code, 200)
        r = self.client.delete("/api/sessions/smoke-t1")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.client.get("/api/sessions/smoke-t1").status_code, 404)

    def test_run_endpoint(self):
        r = self.client.post("/api/run", json={"cmd": "echo hello-vm"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("hello-vm", (r.json().get("result") or ""))

    def test_git_commit_requires_message(self):
        r = self.client.post("/api/git/commit", json={"path": ".", "message": ""})
        self.assertEqual(r.status_code, 400)

    def test_models(self):
        r = self.client.get("/api/models")
        self.assertEqual(r.status_code, 200)
        self.assertIn("model", r.json())

    def test_tunnel_status(self):
        r = self.client.get("/api/tunnel/status")
        self.assertEqual(r.status_code, 200)
        d = r.json()
        self.assertIn("installed", d)
        self.assertIn("running", d)

    def test_tts_requires_text(self):
        r = self.client.post("/api/tts", json={"text": ""})
        self.assertEqual(r.status_code, 400)

    def test_stt_fallback_text(self):
        r = self.client.post("/api/stt", json={"text": "hello"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json().get("text"), "hello")

    def test_humanize_endpoint(self):
        r = self.client.post("/api/humanize", json={"text": "It is important to note that this is significant. Furthermore, many experts believe it is crucial."})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json().get("ok"))
        self.assertIn("ai_score_raw", r.json())
        self.assertIn("ai_score", r.json())

    def test_humanize_requires_text(self):
        r = self.client.post("/api/humanize", json={"text": ""})
        self.assertEqual(r.status_code, 400)

    def test_settings_crud(self):
        r = self.client.get("/api/settings")
        self.assertEqual(r.status_code, 200)
        self.assertIn("humanize_output", r.json())
        r = self.client.post("/api/settings", json={"humanize_output": True, "detect_ai_score": True})
        self.assertEqual(r.status_code, 200)
        r = self.client.get("/api/settings")
        self.assertTrue(r.json().get("humanize_output"))
        self.assertTrue(r.json().get("detect_ai_score"))
        r = self.client.post("/api/settings", json={"humanize_output": False, "detect_ai_score": False})
        self.assertEqual(r.status_code, 200)


if __name__ == "__main__":
    unittest.main(verbosity=2)
