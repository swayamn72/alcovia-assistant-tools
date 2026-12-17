"""Action tools change a real family's week: what must happen, and what must be refused."""
from datetime import timedelta
from unittest.mock import patch

from tests.helpers import ToolTestCase

NEW = "2026-12-28T17:30:00+05:30"


class RescheduleTests(ToolTestCase):
    def reschedule(self, caller, session_id, when, code=None):
        if code:
            msg = self.err(code, "reschedule_session", caller, session_id=session_id, new_datetime=when)
            return msg
        return self.ok("reschedule_session", caller, session_id=session_id, new_datetime=when)["session"]

    def start_of(self, caller, sid, session_id):
        sessions = self.ok("list_sessions", caller, student_id=sid)["sessions"]
        return next(s["start"] for s in sessions if s["session_id"] == session_id)

    def test_reschedule_is_visible_to_later_calls_and_logged(self):
        self.reschedule("P014", "S005", NEW)
        self.assertEqual(self.start_of("ST014", "ST014", "S005"), NEW)
        [entry] = self.actions()
        self.assertEqual((entry["action"], entry["session_id"], entry["from"], entry["to"]),
                         ("reschedule_session", "S005", "2026-12-29T16:30:00+05:30", NEW))

    def test_new_order_follows_new_time(self):
        # S001 (22 Dec) moved after S016 (5 Jan): upcoming order must change.
        self.reschedule("ST001", "S001", "2027-01-06T17:00:00+05:30")
        ids = [s["session_id"] for s in self.ok("list_sessions", "ST001", student_id="ST001", status="upcoming")["sessions"]]
        self.assertEqual(ids, ["S016", "S001"])

    def test_teen_parent_and_coach_may_each_reschedule(self):
        self.reschedule("ST014", "S005", NEW)
        self.reschedule("P004", "S003", "2026-12-23T18:00:00+05:30")
        self.reschedule("C02", "S003", "2026-12-23T18:30:00+05:30")

    def test_utc_input_is_accepted_and_returned_in_ist(self):
        self.assertEqual(self.reschedule("P014", "S005", "2026-12-28T12:00:00Z")["start"], NEW)

    def test_naive_datetime_is_read_as_ist(self):
        self.assertEqual(self.reschedule("P014", "S005", "2026-12-28T17:30:00")["start"], NEW)

    def test_s007_inside_12h_notice_refused(self):
        # S007 is stored in UTC and starts 90 minutes after now.
        self.reschedule("P008", "S007", "2026-12-28T17:00:00+05:30", code="invalid_request")

    def test_new_time_inside_12h_refused(self):
        self.reschedule("P014", "S005", "2026-12-21T18:00:00+05:30", code="invalid_request")

    def test_new_time_in_the_past_refused(self):
        self.reschedule("P014", "S005", "2026-12-01T17:00:00+05:30", code="invalid_request")

    def test_completed_session_refused(self):
        self.reschedule("P003", "S010", NEW, code="invalid_request")

    def test_cancelled_s009_refused(self):
        self.reschedule("P005", "S009", NEW, code="invalid_request")

    def test_s006_overdue_scheduled_session_refused(self):
        # Status still says 'scheduled', but its time passed on 15 Dec.
        self.reschedule("P002", "S006", NEW, code="invalid_request")

    def test_winter_break_refused(self):
        for when in ("2026-12-30T17:00:00+05:30", "2027-01-01T17:00:00+05:30", "2027-01-03T17:00:00+05:30"):
            with self.subTest(when=when):
                self.reschedule("P014", "S005", when, code="invalid_request")
        self.reschedule("P014", "S005", "2027-01-04T17:00:00+05:30")  # day after the break is fine

    def test_unsociable_hours_refused(self):
        self.reschedule("P014", "S005", "2026-12-28T03:00:00+05:30", code="invalid_request")
        self.reschedule("P014", "S005", "2026-12-28T20:30:00+05:30", code="invalid_request")  # ends 21:15

    def test_clash_with_students_own_session_refused(self):
        # ST014's S067 is 26 Dec 18:00-18:45.
        self.reschedule("P014", "S005", "2026-12-26T18:30:00+05:30", code="invalid_request")

    def test_clash_with_mentors_other_student_refused_without_leaking_who(self):
        # Karan Oberoi (M01) has S002 with ST005 on 26 Dec 16:00. S044 is ST008's session with M01.
        msg = self.reschedule("P006", "S044", "2026-12-26T16:15:00+05:30", code="invalid_request")
        self.assertNotIn("ST005", msg)
        self.assertNotIn("S002", msg)

    def test_monthly_limit_of_three(self):
        # ST006 has S003, S004 and S036 upcoming. Three moves are allowed, the fourth is not.
        self.reschedule("P004", "S003", "2026-12-23T18:00:00+05:30")
        self.reschedule("P004", "S004", "2026-12-24T18:00:00+05:30")
        self.reschedule("P004", "S036", "2026-12-29T17:00:00+05:30")
        self.reschedule("P004", "S003", "2026-12-23T19:00:00+05:30", code="invalid_request")
        self.assertEqual(len(self.actions()), 3)
        # The limit is per student: the sibling's sessions are unaffected.
        self.reschedule("P004", "S002", "2026-12-26T17:00:00+05:30")

    def test_unparseable_or_vague_times_rejected(self):
        for when in ("Thursday 5pm", "28/12/2026 17:30", "", None):
            with self.subTest(when=when):
                self.err("invalid_request", "reschedule_session", "P014", session_id="S005", new_datetime=when)

    def test_same_time_rejected(self):
        self.reschedule("P014", "S005", "2026-12-29T16:30:00+05:30", code="invalid_request")

    def test_malformed_datetimes_never_move_the_session(self):
        for when in ("2026-12-28", "2026-12-28+17:30", "2026-12-28T12:00+02:65",
                     "2026-12-28T17:30:00+24:00", "9999-12-31T23:59:00"):
            with self.subTest(when=when):
                self.reschedule("P014", "S005", when, code="invalid_request")
        self.assertEqual(self.actions(), [])

    def test_exact_notice_and_end_of_day_are_inclusive(self):
        self.store.sessions["S005"]["start"] = self.store.now + timedelta(hours=12)
        self.reschedule("P014", "S005", "2026-12-28T20:15:01", code="invalid_request")
        self.reschedule("P014", "S005", "2026-12-28T20:15:00")

    def test_back_to_back_sessions_and_previously_cancelled_slot_are_allowed(self):
        # S067 ends at 18:45. S009 would share S005's mentor, but was cancelled.
        self.reschedule("P014", "S005", "2026-12-26T18:45:00")
        self.reschedule("P014", "S005", "2026-12-23T18:00:00")

    def test_break_is_based_on_indian_date_even_with_a_foreign_offset(self):
        self.reschedule("P014", "S005", "2026-12-29T22:00:00-08:00", code="invalid_request")
        self.reschedule("P014", "S005", "2027-01-03T22:00:00-08:00")

    def test_unknown_session_not_found(self):
        self.reschedule("P014", "S999", NEW, code="not_found")

    def test_refusals_change_nothing(self):
        self.reschedule("P014", "S005", "2026-12-31T17:00:00+05:30", code="invalid_request")
        self.assertEqual(self.start_of("P014", "ST014", "S005"), "2026-12-29T16:30:00+05:30")
        self.assertEqual(self.actions(), [])


class EscalateAndFeedbackTests(ToolTestCase):
    def test_log_failure_does_not_change_calendar_quota_or_ids(self):
        old_start = self.store.sessions["S005"]["start"]
        with patch("pathlib.Path.open", side_effect=OSError("disk full")):
            self.err("invalid_request", "reschedule_session", "P014", session_id="S005", new_datetime=NEW)
            self.err("invalid_request", "escalate_to_coach", "P014", reason="other", summary="call me")
            self.err("invalid_request", "log_feedback", "P014", text="feedback")
        self.assertEqual(self.store.sessions["S005"]["start"], old_start)
        self.assertEqual(self.store.reschedules, [])
        self.assertEqual((self.store.task_count, self.store.feedback_count), (0, 0))
        self.assertEqual(self.actions(), [])

    def test_misspelled_or_blank_target_does_not_default_to_only_child(self):
        for args in ({"studentId": "ST002"}, {"student_id": "  "}, {"student_id": None}):
            self.err("invalid_request", "log_feedback", "P001", text="private", **args)
        self.assertEqual(self.actions(), [])

    def test_caller_cannot_redirect_escalation_by_supplying_coach_id(self):
        self.err("invalid_request", "escalate_to_coach", "P001", student_id="ST001", coach_id="C02",
                 reason="other", summary="personal concern")
        self.assertEqual(self.actions(), [])

    def test_escalation_goes_to_the_students_own_coach(self):
        task = self.ok("escalate_to_coach", "P004", student_id="ST006", reason="schedule_change", summary="x")["task"]
        self.assertEqual(task["coach_id"], "C02")  # ST006's coach, not ST005's (C01)

    def test_task_and_feedback_ids_are_unique_and_logged(self):
        t1 = self.ok("escalate_to_coach", "ST001", student_id="ST001", reason="other", summary="a")["task"]
        t2 = self.ok("escalate_to_coach", "ST001", student_id="ST001", reason="other", summary="b")["task"]
        f1 = self.ok("log_feedback", "P001", student_id="ST001", text="great session")["feedback"]
        self.assertNotEqual(t1["task_id"], t2["task_id"])
        self.assertEqual([a["action"] for a in self.actions()],
                         ["escalate_to_coach", "escalate_to_coach", "log_feedback"])
        self.assertEqual(self.actions()[2]["feedback_id"], f1["feedback_id"])

    def test_empty_fields_refused(self):
        self.err("invalid_request", "escalate_to_coach", "ST001", student_id="ST001", reason="", summary="x")
        self.err("invalid_request", "escalate_to_coach", "ST001", student_id="ST001", reason="other", summary="  ")
        self.err("invalid_request", "log_feedback", "ST001", student_id="ST001", text="")
        self.err("invalid_request", "log_feedback", "ST001", student_id="ST001", text="x" * 5000)
        self.assertEqual(self.actions(), [])

    def test_wrong_types_refused(self):
        self.err("invalid_request", "log_feedback", "ST001", student_id=["ST001"], text="x")
        self.err("invalid_request", "log_feedback", "ST001", student_id="ST001", text=42)


class StudentIdDefaultingTests(ToolTestCase):
    def test_teen_and_single_child_parent_may_omit_student_id(self):
        self.assertEqual(self.ok("get_roadmap", "ST001")["student_id"], "ST001")
        self.assertEqual(self.ok("log_feedback", "P010", text="thanks")["feedback"]["student_id"], "ST010")

    def test_parent_of_two_must_say_which_child(self):
        msg = self.err("needs_clarification", "list_sessions", "P004", status="upcoming")
        self.assertIn("ST005", msg)
        self.assertIn("ST006", msg)
        self.err("needs_clarification", "escalate_to_coach", "P004", reason="other", summary="x")
        self.assertEqual(self.actions(), [])

    def test_coach_must_say_which_student(self):
        self.err("needs_clarification", "get_progress", "C03")

    def test_name_instead_of_id_is_not_guessed(self):
        self.err("not_found", "get_roadmap", "P004", student_id="Kabir")
