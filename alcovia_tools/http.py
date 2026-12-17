"""HTTP layer: routing and JSON only. No business rules here."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .catalog import TOOLS as CATALOG
from .errors import INVALID_REQUEST, NOT_FOUND, ToolError
from .tools import call_tool


def make_server(store, host="127.0.0.1", port=8000):
    lock = threading.Lock()  # one call at a time: actions read-then-write shared state

    class Handler(BaseHTTPRequestHandler):
        def _send(self, status, payload):
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path.rstrip("/") == "/tools":
                return self._send(200, {"tools": CATALOG})
            self._send(404, ToolError(NOT_FOUND, "Unknown endpoint.").envelope())

        def do_POST(self):
            path = self.path.rstrip("/")
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b""
            if path == "/reset":
                with lock:
                    store.reset()
                return self._send(200, {"ok": True, "data": {"reset": True}})
            if not path.startswith("/tools/"):
                return self._send(404, ToolError(NOT_FOUND, "Unknown endpoint.").envelope())
            try:
                body = json.loads(raw.decode("utf-8") or "null")
            except (UnicodeDecodeError, json.JSONDecodeError):
                return self._send(200, ToolError(INVALID_REQUEST, "Request body is not valid JSON.").envelope())
            try:
                with lock:
                    result = call_tool(store, path[len("/tools/"):], body)
            except Exception:  # never leak a stack trace; still answer in the envelope
                result = {"ok": False, "error": {"code": INVALID_REQUEST,
                                                 "message": "The request could not be processed."}}
            self._send(200, result)

        def log_message(self, fmt, *args):
            pass

    return ThreadingHTTPServer((host, port), Handler)
