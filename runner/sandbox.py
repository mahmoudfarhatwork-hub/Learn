"""Run learner programs in disposable, network-isolated Docker containers."""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any

SUPPORTED_LANGUAGES = {"python", "javascript", "c"}
MAX_CODE_BYTES = 32 * 1024
MAX_OUTPUT_CHARS = 20_000
RUN_TIMEOUT_SECONDS = 7
DEFAULT_IMAGE = "nyxlearn-sandbox:local"


class SandboxError(RuntimeError):
    pass


class DockerSandbox:
    """Local educational runner. Docker, not Python eval(), is the isolation boundary."""

    def __init__(self, image: str | None = None) -> None:
        self.image = image or os.environ.get("NYX_RUNNER_IMAGE", DEFAULT_IMAGE)

    @staticmethod
    def docker_available() -> bool:
        return shutil.which("docker") is not None

    def image_ready(self) -> bool:
        if not self.docker_available():
            return False
        try:
            result = subprocess.run(
                ["docker", "image", "inspect", self.image],
                capture_output=True, text=True, timeout=4, check=False,
            )
            return result.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            return False

    @staticmethod
    def _language_command(language: str) -> list[str]:
        commands = {
            "python": [
                "/bin/sh", "-lc",
                "mkdir -p /tmp/work && cp /input/main.py /tmp/work/main.py "
                "&& cd /tmp/work && python3 -I main.py",
            ],
            "javascript": [
                "/bin/sh", "-lc",
                "mkdir -p /tmp/work && cp /input/main.js /tmp/work/main.js "
                "&& cd /tmp/work && node --disable-proto=throw main.js",
            ],
            "c": [
                "/bin/sh", "-lc",
                "mkdir -p /tmp/work && cp /input/main.c /tmp/work/main.c "
                "&& cd /tmp/work && gcc -std=c11 -O2 -Wall -Wextra "
                "-o /tmp/nyx-program main.c && /tmp/nyx-program",
            ],
        }
        if language not in commands:
            raise ValueError("اللغة غير مدعومة. المتاح: Python وJavaScript وC.")
        return commands[language]

    def _docker_args(self, language: str, workspace: Path, name: str) -> list[str]:
        return [
            "docker", "run", "--rm", "--init", "--name", name,
            "--network", "none",
            "--memory=128m", "--memory-swap=128m", "--cpus=0.5", "--pids-limit=32",
            "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges",
            "--user=10001:10001",
            "--ulimit", "nofile=64:64", "--ulimit", "nproc=32:32",
            "--tmpfs", "/tmp:rw,nosuid,nodev,size=16m,uid=10001,gid=10001",
            "--mount", f"type=bind,src={workspace.resolve()},dst=/input,readonly",
            self.image, *self._language_command(language),
        ]

    def run(self, language: str, code: str) -> dict[str, Any]:
        if language not in SUPPORTED_LANGUAGES:
            raise ValueError("اللغة غير مدعومة. المتاح: Python وJavaScript وC.")
        if not isinstance(code, str) or not code.strip():
            raise ValueError("اكتب كودًا أولًا.")
        encoded = code.encode("utf-8")
        if len(encoded) > MAX_CODE_BYTES:
            raise ValueError(f"حجم الكود أكبر من الحد المسموح ({MAX_CODE_BYTES} bytes).")
        if not self.docker_available():
            raise SandboxError("Docker غير مثبت أو غير متاح في PATH. راجع runner/README.md.")
        if not self.image_ready():
            raise SandboxError(f"صورة التشغيل {self.image} غير مبنية. شغّل runner/build-image.ps1.")

        name = f"nyxlearn-{uuid.uuid4().hex[:16]}"
        started = time.monotonic()
        with tempfile.TemporaryDirectory(prefix="nyxlearn-code-") as directory:
            workspace = Path(directory)
            filename = {"python": "main.py", "javascript": "main.js", "c": "main.c"}[language]
            (workspace / filename).write_bytes(encoded)
            try:
                result = subprocess.run(
                    self._docker_args(language, workspace, name),
                    capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=RUN_TIMEOUT_SECONDS, check=False,
                )
            except subprocess.TimeoutExpired:
                try:
                    subprocess.run(["docker", "kill", name], capture_output=True,
                                   timeout=2, check=False)
                except (OSError, subprocess.TimeoutExpired):
                    pass
                return {
                    "ok": False, "timed_out": True, "exit_code": None,
                    "stdout": "",
                    "stderr": f"تجاوز التنفيذ حد {RUN_TIMEOUT_SECONDS} ثوانٍ وتم إيقاف الحاوية.",
                    "duration_ms": int((time.monotonic() - started) * 1000),
                }
            except OSError as exc:
                raise SandboxError(f"تعذر تشغيل Docker: {exc}") from exc

        return {
            "ok": result.returncode == 0,
            "timed_out": False,
            "exit_code": result.returncode,
            "stdout": result.stdout[-MAX_OUTPUT_CHARS:],
            "stderr": result.stderr[-MAX_OUTPUT_CHARS:],
            "duration_ms": int((time.monotonic() - started) * 1000),
        }
