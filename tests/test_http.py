"""The real HTTP service: envelope on every path, GET /tools, POST /reset."""
import json
import threading
import unittest
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from tests.helpers import DATA, temporary_log

from alcovia_tools.http import make_server
from alcovia_tools.store import Store


class HttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.log_path = temporary_log()
        cls.addClassCleanup(cls.log_path.unlink, missing_ok=True)
        cls.store = Store(DATA, cls.log_path)
        cls.server = make_server(cls.store, "127.0.0.1", 0)
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        self.assertTrue(self.post("/reset", {})["ok"])

    def request(self, method, path, raw=None):
        req = urllib.request.Request(self.base + path, data=raw, method=method,
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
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
            self.assertIn("needs_clarification", t["description"])
            schema = t["input_schema"]
            self.assertEqual(schema["type"], "object")
            self.assertFalse(schema["additionalProperties"])
            self.assertTrue(set(schema.get("required", [])) <= schema["properties"].keys())
            self.assertFalse({"caller_id", "role"} & schema["properties"].keys())

    def test_all_sample_calls_through_http_and_action_log(self):
        samples = json.loads((DATA / "sample_calls.json").read_text(encoding="utf-8"))
        for case in samples:
            with self.subTest(tool=case["tool"]):
                result = self.post("/tools/" + case["tool"], case["request"])
                self.assertEqual(result, case["response"])
        actions = [json.loads(line) for line in self.log_path.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([entry["action"] for entry in actions],
                         ["reschedule_session", "escalate_to_coach", "log_feedback"])
        self.assertTrue(all(entry["at"] == "2026-12-21T10:00:00+05:30" for entry in actions))

    def test_two_families_competing_for_one_mentor_slot(self):
        # Both S001 and S044 have mentor M01. Only one move may succeed.
        start = threading.Barrier(2, timeout=5)

        def move(caller, session):
            start.wait()
            return self.tool("reschedule_session", caller, "parent", session_id=session,
                             new_datetime="2026-12-28T17:30:00+05:30")

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(move, ["P001", "P006"], ["S001", "S044"]))
        self.assertCountEqual([result["ok"] for result in results], [True, False])
        winner = next(result["data"]["session"] for result in results if result["ok"])
        loser = next(result["error"] for result in results if not result["ok"])
        self.assertEqual(loser["code"], "invalid_request")
        self.assertNotIn(winner["student_id"], loser["message"])
        self.assertNotIn(winner["session_id"], loser["message"])
        self.assertEqual(json.loads(self.log_path.read_text())["session_id"], winner["session_id"])

    def test_ambiguous_requests_cannot_write_or_clear_the_log(self):
        self.tool("log_feedback", "ST001", "teen", text="keep this")
        before = self.log_path.read_bytes()
        self.assertTrue(before)
        duplicate = (b'{"role":"teen","caller_id":"ST001","caller_id":"ST002",'
                     b'"args":{"text":"ambiguous"}}')
        for path, raw in (("/tools/log_feedback", duplicate), ("/reset", b"broken"),
                          ("/reset", b"null"), ("/reset", b'{"action":"undo"}')):
            status, result = self.request("POST", path, raw)
            self.assertEqual(status, 200)
            self.assertEqual(result["error"]["code"], "invalid_request")
        self.assertEqual(self.log_path.read_bytes(), before)

    def test_failed_reload_preserves_calendar_and_log(self):
        new = "2026-12-28T17:30:00+05:30"
        self.assertTrue(self.tool("reschedule_session", "P014", "parent",
                                  session_id="S005", new_datetime=new)["ok"])
        before = self.log_path.read_bytes()
        with patch.object(self.store, "_load", side_effect=OSError("unavailable")):
            self.assertFalse(self.post("/reset", {})["ok"])
        sessions = self.tool("list_sessions", "ST014", "teen", status="upcoming")["data"]["sessions"]
        self.assertEqual(next(s["start"] for s in sessions if s["session_id"] == "S005"), new)
        self.assertEqual(self.log_path.read_bytes(), before)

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
            b"\xff",
            b"[" * 1500 + b"]" * 1500,
            b'{"caller_id":"ST001","role":"teen","args":{"student_id":"\\ud800"}}',
            b'{"caller_id":"ST001","role":"teen","args":null}',
            json.dumps([1, 2]).encode(),
            json.dumps({"caller_id": "ST001", "role": "teen", "args": "ST001"}).encode(),
            json.dumps({"role": "teen", "args": {}}).encode(),
            b"",
        ]
        for raw in cases:
            with self.subTest(raw=raw):
                status, body = self.request("POST", "/tools/get_roadmap", raw)
                self.assertEqual(status, 200)
                self.assertFalse(body["ok"])
                self.assertIn(body["error"]["code"], ("invalid_request", "forbidden"))

    def test_unknown_tool(self):
        body = self.tool("delete_student", "C01", "coach", student_id="ST001")
        self.assertEqual(body["error"]["code"], "not_found")


if __name__ == "__main__":
    unittest.main()
