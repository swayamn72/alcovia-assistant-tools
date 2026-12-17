"""HTTP routing, request framing and the shared response envelope."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .catalog import TOOLS as CATALOG
from .errors import INVALID_REQUEST, NOT_FOUND, ToolError
from .tools import call_tool

MAX_BODY = 64 * 1024  # room for 2,000 characters even with JSON Unicode escapes


def _unique_fields(pairs):
    """Do not let a second role, target or time override the first."""
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("Duplicate JSON field")
        obj[key] = value
    return obj


def make_server(store, host="127.0.0.1", port=8000):
    lock = threading.Lock()  # keep validation, log append and mutation together

    class Handler(BaseHTTPRequestHandler):
        def _send(self, status, payload):
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _read_json(self):
            lengths = self.headers.get_all("Content-Length", [])
            if len(lengths) > 1 or "Transfer-Encoding" in self.headers:
                raise ValueError("Expected a single content length")
            header = lengths[0] if lengths else "0"
            if not header.isdecimal():
                raise ValueError("Invalid body length")
            length = int(header)
            if length > MAX_BODY:
                raise ValueError("Body too large")
            if length == 0:
                return {}
            self.connection.settimeout(5)
            raw = self.rfile.read(length)
            if len(raw) != length:
                raise ValueError("Incomplete body")
            return json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_fields)

        def do_GET(self):
            if self.path.rstrip("/") == "/tools":
                return self._send(200, {"tools": CATALOG})
            self._send(404, ToolError(NOT_FOUND, "Unknown endpoint.").envelope())

        def do_POST(self):
            path = self.path.rstrip("/")
            if path != "/reset" and not path.startswith("/tools/"):
                return self._send(404, ToolError(NOT_FOUND, "Unknown endpoint.").envelope())
            try:
                body = self._read_json()
            except (ValueError, RecursionError, TimeoutError):
                error = ToolError(INVALID_REQUEST, "Send one valid UTF-8 JSON object of at most 64 KiB.")
                return self._send(200, error.envelope())

            with lock:
                if path != "/reset":
                    result = call_tool(store, path[len("/tools/"):], body)
                elif body != {}:
                    result = ToolError(INVALID_REQUEST, "Reset takes no arguments.").envelope()
                else:
                    try:
                        store.reset()
                        result = {"ok": True, "data": {"reset": True}}
                    except (OSError, ValueError, KeyError):
                        result = ToolError(INVALID_REQUEST, "Could not restore the dataset.").envelope()
            self._send(200, result)

        def log_message(self, fmt, *args):
            pass

    return ThreadingHTTPServer((host, port), Handler)
