"""The real HTTP service: envelope on every path, GET /tools, POST /reset."""
import json
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path

from helpers import DATA

from alcovia_tools.http import make_server
from alcovia_tools.store import Store


class HttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.log_path = Path(cls._tmp.name) / "actions_log.jsonl"
        cls.server = make_server(Store(DATA, cls.log_path), "127.0.0.1", 0)
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls._tmp.cleanup()

    def setUp(self):
        self.post("/reset", {})

    def request(self, method, path, raw=None):
        req = urllib.request.Request(self.base + path, data=raw, method=method,
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req) as resp:
                return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as err:
            return err.code, json.loads(err.read())

    def post(self, path, body):
        return self.request("POST", path, json.dumps(body).encode())[1]

    def tool(self, name, caller_id, role, **args):
        return self.post(f"/tools/{name}", {"caller_id": caller_id, "role": role, "args": args})

    def test_get_tools_describes_all_eight(self):
        status, body = self.request("GET", "/tools")
        self.assertEqual(status, 200)
        names = [t["name"] for t in body["tools"]]
        self.assertEqual(names, ["list_students", "get_roadmap", "list_sessions", "get_progress", "search_faqs",
                                 "reschedule_session", "escalate_to_coach", "log_feedback"])
        for t in body["tools"]:
            self.assertGreater(len(t["description"]), 100)
            self.assertEqual(t["input_schema"]["type"], "object")

    def test_reset_restores_data_and_clears_log(self):
        moved = self.tool("reschedule_session", "P014", "parent", session_id="S005",
                          new_datetime="2026-12-28T17:30:00+05:30")
        self.assertTrue(moved["ok"])
        self.assertTrue(self.tool("escalate_to_coach", "P014", "parent", student_id="ST014",
                                  reason="other", summary="x")["ok"])
        self.assertEqual(len(self.log_path.read_text().splitlines()), 2)

        self.assertEqual(self.post("/reset", {}), {"ok": True, "data": {"reset": True}})
        self.assertEqual(self.log_path.read_text(), "")
        sessions = self.tool("list_sessions", "P014", "parent", student_id="ST014", status="upcoming")["data"]["sessions"]
        self.assertEqual(sessions[-1]["start"], "2026-12-29T16:30:00+05:30")
        task = self.tool("escalate_to_coach", "P014", "parent", student_id="ST014", reason="other", summary="x")
        self.assertEqual(task["data"]["task"]["task_id"], "T-0001")

    def test_malformed_requests_still_get_the_envelope(self):
        cases = [
            b"not json",
            json.dumps([1, 2]).encode(),
            json.dumps({"caller_id": "ST001", "role": "teen", "args": "ST001"}).encode(),
            json.dumps({"role": "teen", "args": {}}).encode(),
            b"",
        ]
        for raw in cases:
            with self.subTest(raw=raw):
                status, body = self.request("POST", "/tools/get_roadmap", raw)
                self.assertFalse(body["ok"])
                self.assertIn(body["error"]["code"], ("invalid_request", "forbidden"))

    def test_unknown_tool(self):
        body = self.tool("delete_student", "C01", "coach", student_id="ST001")
        self.assertEqual(body["error"]["code"], "not_found")


if __name__ == "__main__":
    unittest.main()
