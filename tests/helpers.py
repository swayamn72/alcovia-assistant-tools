import json
import tempfile
import unittest
from pathlib import Path

from alcovia_tools.store import Store
from alcovia_tools.tools import call_tool

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

ROLE_BY_PREFIX = {"ST": "teen", "P": "parent", "C": "coach"}


def temporary_log():
    # Close the handle before Store reopens the file on Windows.
    with tempfile.NamedTemporaryFile(suffix=".jsonl", delete=False) as log:
        return Path(log.name)


def role_of(caller_id):
    return "teen" if caller_id.startswith("ST") else ROLE_BY_PREFIX[caller_id[0]]


class ToolTestCase(unittest.TestCase):
    """Fresh dataset and empty action log for every test."""

    def setUp(self):
        self.log_path = temporary_log()
        self.addCleanup(self.log_path.unlink, missing_ok=True)
        self.store = Store(DATA, self.log_path)

    def call(self, tool, caller_id, role=None, **args):
        return call_tool(self.store, tool, {"caller_id": caller_id, "role": role_of(caller_id) if role is None else role, "args": args})

    def ok(self, tool, caller_id, role=None, **args):
        resp = self.call(tool, caller_id, role, **args)
        self.assertTrue(resp["ok"], f"expected ok, got {resp}")
        return resp["data"]

    def err(self, code, tool, caller_id, role=None, **args):
        resp = self.call(tool, caller_id, role, **args)
        self.assertFalse(resp["ok"], f"expected {code}, got {resp}")
        self.assertEqual(resp["error"]["code"], code, resp["error"]["message"])
        self.assertTrue(resp["error"]["message"])
        return resp["error"]["message"]

    def actions(self):
        text = self.log_path.read_text(encoding="utf-8")
        return [json.loads(line) for line in text.splitlines() if line.strip()]
