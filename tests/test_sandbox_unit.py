from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "runner"))

from sandbox import DockerSandbox, MAX_CODE_BYTES  # noqa: E402


class SandboxGuardTests(unittest.TestCase):
    def test_only_python_javascript_and_c_are_supported(self) -> None:
        self.assertEqual(DockerSandbox._language_command("python")[0:2], ["/bin/sh", "-lc"])
        self.assertEqual(DockerSandbox._language_command("javascript")[0:2], ["/bin/sh", "-lc"])
        self.assertEqual(DockerSandbox._language_command("c")[0:2], ["/bin/sh", "-lc"])
        with self.assertRaises(ValueError):
            DockerSandbox._language_command("bash")

    def test_code_size_is_checked_before_docker_is_called(self) -> None:
        sandbox = DockerSandbox("missing-image")
        with self.assertRaisesRegex(ValueError, "حجم الكود"):
            sandbox.run("python", "x" * (MAX_CODE_BYTES + 1))

    def test_blank_code_is_rejected_before_docker_is_called(self) -> None:
        with self.assertRaisesRegex(ValueError, "اكتب كودًا"):
            DockerSandbox().run("python", "   ")

    def test_docker_command_enforces_isolation_and_resource_limits(self) -> None:
        sandbox = DockerSandbox("nyxlearn-sandbox:test")
        with tempfile.TemporaryDirectory() as directory:
            args = sandbox._docker_args("python", Path(directory), "nyxlearn-test")
        joined = "\n".join(args)
        self.assertIn("--network\nnone", joined)
        self.assertIn("--memory=128m", joined)
        self.assertIn("--memory-swap=128m", joined)
        self.assertIn("--cpus=0.5", joined)
        self.assertIn("--pids-limit=32", joined)
        self.assertIn("--read-only", joined)
        self.assertIn("rw,exec,nosuid,nodev,size=16m", joined)
        self.assertIn("--cap-drop=ALL", joined)
        self.assertIn("--security-opt=no-new-privileges", joined)
        self.assertIn("dst=/input,readonly", joined)
        self.assertIn("--user=10001:10001", joined)


if __name__ == "__main__":
    unittest.main()
