from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "runner"))

from sandbox import DockerSandbox  # noqa: E402


@unittest.skipUnless(os.environ.get("NYX_RUNNER_DOCKER_TESTS") == "1",
                     "Docker integration runs in the dedicated CI sandbox job.")
class DockerSandboxIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.sandbox = DockerSandbox(os.environ.get("NYX_RUNNER_IMAGE", "nyxlearn-sandbox:ci"))

    def test_python_execution(self) -> None:
        result = self.sandbox.run("python", "print(2 + 3)")
        self.assertTrue(result["ok"], result)
        self.assertIn("5", result["stdout"])

    def test_javascript_execution(self) -> None:
        result = self.sandbox.run("javascript", "console.log(6 * 7)")
        self.assertTrue(result["ok"], result)
        self.assertIn("42", result["stdout"])

    def test_c_execution(self) -> None:
        result = self.sandbox.run("c", '#include <stdio.h>\nint main(void) { puts("Nyx C"); return 0; }')
        self.assertTrue(result["ok"], result)
        self.assertIn("Nyx C", result["stdout"])

    def test_network_is_disabled(self) -> None:
        code = (
            "import socket\n"
            "s = socket.socket()\n"
            "try:\n"
            "    s.settimeout(1)\n"
            "    s.connect(('1.1.1.1', 53))\n"
            "except OSError:\n"
            "    print('network blocked')\n"
            "else:\n"
            "    raise SystemExit('unexpected network access')\n"
            "finally:\n"
            "    s.close()\n"
        )
        result = self.sandbox.run("python", code)
        self.assertTrue(result["ok"], result)
        self.assertIn("network blocked", result["stdout"])


if __name__ == "__main__":
    unittest.main()
