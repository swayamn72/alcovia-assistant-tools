"""Read tools on messy data: each test names the problem found in data/ and the expected answer."""
import json

from tests.helpers import DATA, ToolTestCase


class SampleCallsTests(ToolTestCase):
    def test_every_sample_call_matches(self):
        for case in json.loads((DATA / "sample_calls.json").read_text(encoding="utf-8")):
            with self.subTest(tool=case["tool"]):
                got = self.call(case["tool"], case["request"]["caller_id"], case["request"]["role"],
                                **case["request"]["args"])
                if case["tool"] == "search_faqs":  # only the first result is specified
                    self.assertEqual(got["data"]["results"][0], case["response"]["data"]["results"][0])
                else:
                    self.assertEqual(got, case["response"])


class StudentTests(ToolTestCase):
    def test_st011_name_with_stray_space_and_lowercase_is_cleaned(self):
        data = self.ok("list_students", "C02", name="khanna")
        self.assertEqual(data["students"], [
            {"student_id": "ST011", "name": "Aarav Khanna", "grade": 11, "coach_id": "C02", "status": "active"}])

    def test_two_aaravs_both_returned_so_the_model_must_ask(self):
        ids = [s["student_id"] for s in self.ok("list_students", "C02", name="aarav")["students"]]
        self.assertEqual(ids, ["ST003", "ST011"])

    def test_paused_student_status_is_reported(self):
        st013 = self.ok("list_students", "P013")["students"][0]
        self.assertEqual(st013["status"], "paused")


class SessionTests(ToolTestCase):
    def ids(self, caller, sid, status=None):
        args = {"student_id": sid} | ({"status": status} if status else {})
        return [s["session_id"] for s in self.ok("list_sessions", caller, **args)["sessions"]]

    def test_duplicate_s057_is_listed_once(self):
        self.assertEqual(self.ids("P012", "ST012").count("S057"), 1)

    def test_upcoming_and_past_split_on_meta_now(self):
        self.assertEqual(self.ids("ST002", "ST002", "upcoming"), ["S020"])
        self.assertEqual(self.ids("ST002", "ST002", "past"), ["S019", "S006", "S017", "S018"])

    def test_s007_utc_time_is_converted_and_still_upcoming(self):
        # "2026-12-21T06:00:00Z" is 11:30 IST, 90 minutes after now (10:00 IST).
        first = self.ok("list_sessions", "ST007", student_id="ST007", status="upcoming")["sessions"][0]
        self.assertEqual((first["session_id"], first["start"]), ("S007", "2026-12-21T11:30:00+05:30"))

    def test_s008_utc_time_is_past(self):
        # "2026-12-20T12:30:00Z" is 18:00 IST the day before now.
        past = self.ok("list_sessions", "ST010", student_id="ST010", status="past")["sessions"]
        self.assertEqual(past[-1]["session_id"], "S008")
        self.assertEqual(past[-1]["start"], "2026-12-20T18:00:00+05:30")

    def test_sorting_uses_real_time_not_string_order(self):
        sessions = self.ok("list_sessions", "C03", student_id="ST010")["sessions"]
        starts = [s["start"] for s in sessions]
        self.assertEqual(starts, sorted(starts))
        self.assertEqual([s["session_id"] for s in sessions], ["S049", "S050", "S051", "S008", "S052"])

    def test_cancelled_s009_is_not_the_next_session(self):
        self.assertEqual(self.ids("ST004", "ST004", "upcoming"), ["S028"])
        self.assertIn("S009", self.ids("ST004", "ST004"))  # still visible in the full list, as cancelled

    def test_s006_overdue_but_still_scheduled_is_past_and_flagged(self):
        data = self.ok("list_sessions", "P002", student_id="ST002", status="past")
        self.assertIn("S006", [s["session_id"] for s in data["sessions"]])
        self.assertTrue(any("S006" in n for n in data["notes"]))

    def test_s068_in_winter_break_is_flagged(self):
        data = self.ok("list_sessions", "P015", student_id="ST015", status="upcoming")
        self.assertEqual([s["session_id"] for s in data["sessions"]], ["S068"])
        self.assertTrue(any("winter break" in n for n in data["notes"]))

    def test_empty_family_summary_becomes_null(self):
        s011 = self.ok("list_sessions", "P009", student_id="ST009", status="past")["sessions"]
        self.assertIsNone(next(s for s in s011 if s["session_id"] == "S011")["summary"])

    def test_bad_status_is_rejected(self):
        self.err("invalid_request", "list_sessions", "ST001", student_id="ST001", status="next")


class RoadmapTests(ToolTestCase):
    def test_st015_has_no_roadmap_and_none_is_invented(self):
        self.err("not_found", "get_roadmap", "P015", student_id="ST015")

    def test_st002_prototype_conflict_with_newer_progress_log_is_surfaced(self):
        # Roadmap (updated 2026-12-01) says 'Build the first prototype' is done;
        # progress log L057 on 2026-12-18 says it is still pending.
        data = self.ok("get_roadmap", "P002", student_id="ST002")
        self.assertEqual(len(data["notes"]), 1)
        self.assertIn("ST002-G1-M2", data["notes"][0])
        self.assertIn("L057", data["notes"][0])

    def test_roadmap_without_conflicts_has_no_notes(self):
        self.assertNotIn("notes", self.ok("get_roadmap", "ST001", student_id="ST001"))

    def test_confirming_a_milestone_does_not_raise_a_false_conflict(self):
        log = next(e for e in self.store.progress if e["log_id"] == "L057")
        log["text"] = "'Build the first prototype' was completed and approved."
        self.assertNotIn("notes", self.ok("get_roadmap", "ST002"))


class ProgressTests(ToolTestCase):
    def entries(self, caller, sid, **rng):
        return self.ok("get_progress", caller, student_id=sid, **rng)["entries"]

    def test_lowercase_st003_log_belongs_to_st003(self):
        self.assertIn("L010", [e["log_id"] for e in self.entries("P003", "ST003")])

    def test_ddmmyyyy_dates_are_normalised_and_filtered(self):
        # L006 is written '17/12/2026'. It must fall inside December and be output as ISO.
        dec = self.entries("ST002", "ST002", **{"from": "2026-12-01", "to": "2026-12-31"})
        self.assertEqual([(e["log_id"], e["date"]) for e in dec],
                         [("L005", "2026-12-07"), ("L006", "2026-12-17"), ("L057", "2026-12-18")])

    def test_ddmmyyyy_read_as_day_first(self):
        # L042 '09/11/2026' is 9 November, not 11 September.
        nov = self.entries("ST011", "ST011", **{"from": "2026-11-01", "to": "2026-11-30"})
        self.assertIn(("L042", "2026-11-09"), [(e["log_id"], e["date"]) for e in nov])

    def test_range_is_inclusive_on_both_ends(self):
        one_day = self.entries("P012", "ST012", **{"from": "2026-12-10", "to": "2026-12-10"})
        self.assertEqual([e["log_id"] for e in one_day], ["L047"])

    def test_no_entries_is_an_empty_list_not_a_guess(self):
        self.assertEqual(self.entries("P015", "ST015"), [])

    def test_bad_ranges_are_rejected(self):
        for start in ("20261201", "2026-W50-2", "2026-02-29", "", None):
            self.err("invalid_request", "get_progress", "ST001", **{"from": start})
        self.err("invalid_request", "get_progress", "ST001", student_id="ST001", **{"from": "2026-12-10", "to": "2026-12-01"})
        self.err("invalid_request", "get_progress", "ST001", student_id="ST001", **{"from": "last week"})
        self.err("invalid_request", "get_progress", "ST001", student_id="ST001", **{"from": "07/12/2026"})


class FaqTests(ToolTestCase):
    def first(self, query, caller="ST001"):
        results = self.ok("search_faqs", caller, query=query)["results"]
        return results[0]["faq_id"] if results else None

    def ids(self, query, caller="ST001"):
        return [r["faq_id"] for r in self.ok("search_faqs", caller, query=query)["results"]]

    def test_outdated_reschedule_policy_f002_never_returned(self):
        self.assertEqual(self.first("How do I reschedule a session?"), "F017")
        self.assertNotIn("F002", self.ids("How do I reschedule a session?"))

    def test_outdated_refund_policy_f003_never_returned(self):
        self.assertEqual(self.first("What is the refund policy?"), "F018")
        self.assertNotIn("F003", self.ids("can I get my money back"))

    def test_paraphrases_find_the_right_entry(self):
        cases = {
            "is there a break over christmas": "F016",
            "can we pay in installments": "F014",
            "UPI": "F014",
            "how many reschedules a month": "F017",
            "rescheduling policy": "F017",
            "how much notice to move a mentor session": "F017",
            "can I change my session time": "F017",
            "can I get my money back": "F018",
            "what's the programme duration": "F001",
            "how long are coach check-ins": "F004",
            "mentor session duration": "F004",
            "how do I contact support": "F022",
            "how do I get in touch with my coach via the app": "F006",
            "how long does it take to switch mentors": "F010",
            "can I get a refund of my payment": "F018",
            "how many times can a session be moved": "F017",
            "does Alcovia help with college applications": "F024",
            "where can I get the app link": "F008",
            "what are the WhatsApp hours": "F022",
            "can my son switch mentors": "F010",
            "what happens if he misses a session": "F005",
            "when are the workshops": "F009",
            "what is alcovia": "F001",
            "who can see my child's data": "F019",
            "is there a discount for a second child": "F015",
        }
        for query, faq_id in cases.items():
            with self.subTest(query=query):
                self.assertEqual(self.first(query), faq_id)

    def test_unanswerable_question_returns_nothing(self):
        # F014 covers payment methods. It gives no price. F004 gives no recording policy.
        for query in ("How do I become an astronaut?", "what's the weather today", "how do I",
                      "How much does the programme cost?", "Can I record my mentor session?",
                      "Is the programme available in Hindi?", "Can students get scholarships?",
                      "Are sessions online?", "Does Alcovia guarantee college admission?", "policy"):
            with self.subTest(query=query):
                data = self.ok("search_faqs", "P001", query=query)
                self.assertEqual(data["results"], [])
                self.assertIn("message", data)

    def test_every_current_question_returns_its_own_answer_first(self):
        raw = json.loads((DATA / "faqs.json").read_text(encoding="utf-8"))
        for faq in raw:
            if faq["faq_id"] in {"F002", "F003"}:
                continue
            caller = "C01" if faq["audience"] == "internal" else "P001"
            with self.subTest(faq=faq["faq_id"]):
                self.assertEqual(self.first(faq["question"], caller), faq["faq_id"])

    def test_empty_query_is_invalid(self):
        self.err("invalid_request", "search_faqs", "ST001", query="   ")
        self.err("invalid_request", "search_faqs", "ST001")
