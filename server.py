"""Start the service:  python server.py   (PORT and HOST env vars are optional)."""
import os
from pathlib import Path

from alcovia_tools.http import make_server
from alcovia_tools.store import Store

ROOT = Path(__file__).resolve().parent

if __name__ == "__main__":
    store = Store(ROOT / "data", ROOT / "actions_log.jsonl")
    host, port = os.environ.get("HOST", "127.0.0.1"), int(os.environ.get("PORT", "8000"))
    server = make_server(store, host, port)
    print(f"Alcovia tool service on http://{host}:{port}  (GET /tools, POST /tools/<name>, POST /reset)")
    server.serve_forever()
