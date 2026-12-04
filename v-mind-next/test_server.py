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


if __name__ == "__main__":
    unittest.main(verbosity=2)
