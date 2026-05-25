"""HTTP server for the automated D&D roleplay router."""

from __future__ import annotations

import argparse
import json
import mimetypes
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from .llm import LLMError
from .orchestrator import RoleplayRouter, RouterError


PROJECT_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = Path(__file__).resolve().parent / "static"


class RoleplayHandler(SimpleHTTPRequestHandler):
    router: RoleplayRouter

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, directory=str(STATIC_DIR), **kwargs)

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/api/health":
            self._send_json({"status": "ok"})
            return
        session_match = _session_route(path, "/api/sessions/", "")
        debug_match = _session_route(path, "/api/sessions/", "/debug")
        try:
            if debug_match:
                self._send_json(self.router.debug_session(debug_match))
                return
            if session_match:
                self._send_json(self.router.public_session(session_match))
                return
        except RouterError as exc:
            self._send_error(HTTPStatus.NOT_FOUND, str(exc))
            return
        if path == "/":
            self.path = "/index.html"
        super().do_GET()

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        try:
            payload = self._read_json()
            if path == "/api/sessions":
                result = self.router.start_session(str(payload.get("initial_state", "")))
                self._send_json(result, HTTPStatus.CREATED)
                return
            action_id = _session_route(path, "/api/sessions/", "/action")
            if action_id:
                self._send_json(self.router.submit_action(action_id, str(payload.get("action", ""))))
                return
            roll_id = _session_route(path, "/api/sessions/", "/roll")
            if roll_id:
                self._send_json(self.router.submit_roll(roll_id, str(payload.get("roll_result", ""))))
                return
            self._send_error(HTTPStatus.NOT_FOUND, "Endpoint not found.")
        except (RouterError, ValueError) as exc:
            self._send_error(HTTPStatus.BAD_REQUEST, str(exc))
        except LLMError as exc:
            self._send_error(HTTPStatus.BAD_GATEWAY, str(exc))

    def log_message(self, fmt: str, *args: object) -> None:
        print(f"[http] {self.address_string()} {fmt % args}")

    def end_headers(self) -> None:
        if self.path.endswith(".js"):
            self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def _read_json(self) -> dict[str, object]:
        length = int(self.headers.get("Content-Length", "0"))
        if length > 1_000_000:
            raise ValueError("Request body is too large.")
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except json.JSONDecodeError as exc:
            raise ValueError("Request body must be valid JSON.") from exc
        if not isinstance(payload, dict):
            raise ValueError("Request body must be a JSON object.")
        return payload

    def _send_json(self, payload: object, status: HTTPStatus = HTTPStatus.OK) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status.value)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_error(self, status: HTTPStatus, message: str) -> None:
        self._send_json({"error": message}, status)


def _session_route(path: str, prefix: str, suffix: str) -> str | None:
    if not path.startswith(prefix) or (suffix and not path.endswith(suffix)):
        return None
    body = path[len(prefix) :]
    if suffix:
        body = body[: -len(suffix)]
    if "/" in body or not body:
        return None
    return body


def run(port: int) -> None:
    RoleplayHandler.router = RoleplayRouter(PROJECT_DIR)
    server = ThreadingHTTPServer(("127.0.0.1", port), RoleplayHandler)
    print(f"Roleplay router available at http://127.0.0.1:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.server_close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the D&D roleplay agent router.")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    run(args.port)


if __name__ == "__main__":
    main()
