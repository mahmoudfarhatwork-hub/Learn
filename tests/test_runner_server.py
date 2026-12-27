from __future__ import annotations

import json
import sys
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "runner"))

from server import RunnerApplication, NyxHTTPServer  # noqa: E402


class FakeSandbox:
    def docker_available(self) -> bool:
        return True

    def image_ready(self) -> bool:
        return True

    def run(self, language: str, code: str) -> dict:
        return {"ok": True, "exit_code": 0, "stdout": f"{language}:{code}", "stderr": "", "duration_ms": 1}


class RunnerHttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = RunnerApplication("test-token")
        cls.app.sandbox = FakeSandbox()
        cls.server = NyxHTTPServer(("127.0.0.1", 0), cls.app)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)
        cls.app.close()

    def request(self, path: str, payload: dict | None = None, token: str | None = "test-token"):
        data = None if payload is None else json.dumps(payload).encode()
        headers = {}
        if data is not None:
            headers["Content-Type"] = "application/json"
        if token is not None:
            headers["X-Nyx-Runner-Token"] = token
        request = urllib.request.Request(
            self.base + path, data=data, headers=headers,
            method="GET" if data is None else "POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=4) as response:
                return response.status, json.loads(response.read().decode())
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read().decode())

    def test_health_is_public_and_reports_service_boundary(self) -> None:
        status, body = self.request("/health", token=None)
        self.assertEqual(status, 200)
        self.assertFalse(body["networked_targets"])

    def test_execution_requires_token(self) -> None:
        status, body = self.request("/run", {"language": "python", "code": "print(1)"}, token=None)
        self.assertEqual(status, 401)
        self.assertIn("token", body["error"].lower())

    def test_execution_routes_to_sandbox(self) -> None:
        status, body = self.request("/run", {"language": "python", "code": "print(1)"})
        self.assertEqual(status, 200)
        self.assertEqual(body["stdout"], "python:print(1)")

    def test_security_lab_is_served_over_real_http(self) -> None:
        status, body = self.request("/labs/idor/attempt", {"values": ["1002"]})
        self.assertEqual(status, 200)
        self.assertTrue(body["ok"])
        self.assertEqual(body["details"]["control_status"], 403)
        self.assertIn("الخادم", body["message"])


if __name__ == "__main__":
    unittest.main()
