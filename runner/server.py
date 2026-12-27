"""Loopback-only HTTP companion for the NyxLearn Docker runner and defensive labs."""
from __future__ import annotations

import argparse
import hmac
import json
import os
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlsplit

from labs import LocalDefensiveLabs
from sandbox import DockerSandbox, SandboxError, WindowsAppContainerSandbox

MAX_REQUEST_BYTES = 40 * 1024
ALLOWED_HOSTS = {"localhost", "127.0.0.1", "::1"}


def _origin_allowed(origin: str | None) -> bool:
    if origin is None or origin == "null" or origin == "capacitor://localhost":
        return True
    try:
        parsed = urlsplit(origin)
        return parsed.scheme == "http" and parsed.hostname in ALLOWED_HOSTS
    except ValueError:
        return False


class RunnerApplication:
    def __init__(self, token: str, image: str | None = None) -> None:
        self.token = token
        if os.name == "nt" and os.environ.get("NYX_NATIVE_RUNNER"):
            self.sandbox = WindowsAppContainerSandbox()
        else:
            self.sandbox = DockerSandbox(image)
        self.labs = LocalDefensiveLabs()
        self.execution_slots = threading.BoundedSemaphore(2)

    def close(self) -> None:
        close_sandbox = getattr(self.sandbox, "close", None)
        if callable(close_sandbox):
            close_sandbox()
        self.labs.close()


class NyxHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address: tuple[str, int], app: RunnerApplication):
        self.app = app
        super().__init__(address, NyxRequestHandler)


class NyxRequestHandler(BaseHTTPRequestHandler):
    server: NyxHTTPServer
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _cors_headers(self) -> dict[str, str]:
        origin = self.headers.get("Origin")
        if origin and _origin_allowed(origin):
            return {
                "Access-Control-Allow-Origin": origin,
                "Vary": "Origin",
                "Access-Control-Allow-Headers": "Content-Type, X-Nyx-Runner-Token",
                "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
            }
        return {}

    def _send(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for name, value in self._cors_headers().items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def _authorized(self) -> bool:
        supplied = self.headers.get("X-Nyx-Runner-Token", "")
        return bool(supplied) and hmac.compare_digest(supplied, self.server.app.token)

    def _read_json(self) -> dict[str, Any]:
        raw_length = self.headers.get("Content-Length", "")
        if not raw_length.isdigit():
            raise ValueError("Content-Length غير صالح.")
        length = int(raw_length)
        if length <= 0 or length > MAX_REQUEST_BYTES:
            raise ValueError("حجم الطلب خارج الحد المسموح.")
        data = json.loads(self.rfile.read(length).decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("جسم الطلب يجب أن يكون JSON object.")
        return data

    def do_OPTIONS(self) -> None:
        origin = self.headers.get("Origin")
        if origin and not _origin_allowed(origin):
            self._send(403, {"error": "Origin غير مسموح."})
            return
        self.send_response(204)
        self.send_header("Content-Length", "0")
        for name, value in self._cors_headers().items():
            self.send_header(name, value)
        self.end_headers()

    def do_GET(self) -> None:
        if self.path == "/health":
            self._send(200, {
                "ok": True, "service": "NyxLearn local runner",
                "docker_available": self.server.app.sandbox.docker_available(),
                "sandbox_image_ready": self.server.app.sandbox.image_ready(),
                "languages": ["python", "javascript", "c"], "labs": 12,
                "networked_targets": False,
            })
            return
        if not self._authorized():
            self._send(401, {"error": "Runner token غير صحيح أو غير موجود."})
            return
        if self.path == "/labs/jwt/fixture":
            self._send(200, {"token": self.server.app.labs.jwt_fixture()})
            return
        self._send(404, {"error": "المسار غير موجود."})

    def do_POST(self) -> None:
        if not self._authorized():
            self._send(401, {"error": "Runner token غير صحيح أو غير موجود."})
            return
        if self.path == "/shutdown":
            self._send(200, {"ok": True, "message": "Stopping NyxLearn local service."})
            threading.Thread(target=self.server.shutdown, daemon=True).start()
            return
        try:
            payload = self._read_json()
        except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            self._send(400, {"error": str(exc)})
            return

        if self.path == "/run":
            language, code = payload.get("language"), payload.get("code")
            if not isinstance(language, str) or not isinstance(code, str):
                self._send(400, {"error": "يجب إرسال language وcode كنص."})
                return
            if not self.server.app.execution_slots.acquire(blocking=False):
                self._send(429, {"error": "هناك عمليتا تشغيل قائمتان بالفعل. حاول بعد انتهائهما."})
                return
            try:
                result = self.server.app.sandbox.run(language, code)
                self._send(200 if result.get("ok") else 422, result)
            except (ValueError, SandboxError) as exc:
                self._send(400 if isinstance(exc, ValueError) else 503, {"error": str(exc)})
            finally:
                self.server.app.execution_slots.release()
            return

        if self.path == "/labs/reset":
            self.server.app.labs.close()
            self.server.app.labs = LocalDefensiveLabs()
            self._send(200, {"ok": True, "message": "تمت إعادة تهيئة بيانات التدريب المحلية."})
            return

        if self.path.startswith("/labs/") and self.path.endswith("/attempt"):
            lab_id = self.path[len("/labs/"):-len("/attempt")].strip("/")
            result = self.server.app.labs.attempt(lab_id, payload.get("values", []))
            self._send(200, result)
            return
        self._send(404, {"error": "المسار غير موجود."})


def build_server(host: str = "127.0.0.1", port: int = 8765,
                 token: str | None = None, image: str | None = None) -> NyxHTTPServer:
    return NyxHTTPServer((host, port), RunnerApplication(token or secrets.token_urlsafe(32), image))


def main() -> None:
    parser = argparse.ArgumentParser(description="NyxLearn local code runner and defensive API labs")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--image", default=None)
    parser.add_argument("--token", default=None, help=argparse.SUPPRESS)
    parser.add_argument("--lan", action="store_true",
                        help="bind to 0.0.0.0 for a phone on the same trusted LAN")
    args = parser.parse_args()
    host = "0.0.0.0" if args.lan else args.host
    token = args.token or secrets.token_urlsafe(32)
    server = build_server(host, args.port, token, args.image)
    print(f"NyxLearn local service: http://127.0.0.1:{args.port}", flush=True)
    print(f"Runner token (paste in app settings; keep private): {token}", flush=True)
    if args.lan:
        print("WARNING: LAN mode exposes the service to the local network. Use a trusted network and firewall.", flush=True)
    print("Learner execution has no network and has resource/time/output limits.", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping NyxLearn local service...", flush=True)
    finally:
        server.shutdown()
        server.server_close()
        server.app.close()


if __name__ == "__main__":
    main()
