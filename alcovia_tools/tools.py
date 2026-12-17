"""The eight tools. Each takes (store, caller, args) and returns the `data` dict or raises ToolError.

Responses are built field by field from whitelists, never by copying a record, so phone
numbers, emails, mentor ids, `logged_by` and mentor internal notes cannot leak.
"""
from datetime import date, datetime, time, timedelta

from . import faq_search
from .access import Caller, identify, resolve_student
from .errors import FORBIDDEN, INVALID_REQUEST, NOT_FOUND, ToolError
from .store import IST, Store, parse_datetime, to_ist_iso

# Policy taken from the newest FAQs (F017 supersedes F002; F016 is the winter break).
RESCHEDULE_NOTICE = timedelta(hours=12)
RESCHEDULES_PER_MONTH = 3
WINTER_BREAK = ((12, 30), (1, 3))           # 30 Dec .. 3 Jan inclusive, IST dates
SESSION_HOURS = (time(8, 0), time(21, 0))   # assumption: sessions start and end within 08:00-21:00 IST
MAX_TEXT = 2000


# ---------- argument helpers ----------

def _optional_str(args, key):
    value = args.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise ToolError(INVALID_REQUEST, f"{key} must be a string.")
    return value.strip() or None


def _required_text(args, key, max_len=MAX_TEXT):
    value = _optional_str(args, key)
    if value is None:
        raise ToolError(INVALID_REQUEST, f"{key} is required and must not be empty.")
    if len(value) > max_len:
        raise ToolError(INVALID_REQUEST, f"{key} is too long (max {max_len} characters).")
    return value


def _optional_date(args, key):
    value = _optional_str(args, key)
    if value is None:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ToolError(INVALID_REQUEST, f"{key} must be a date in YYYY-MM-DD format, got {value!r}.")


# ---------- serializers (the only shapes that leave the service) ----------

def _student_out(s):
    return {k: s[k] for k in ("student_id", "name", "grade", "coach_id", "status")}


def _session_out(s):
    return {
        "session_id": s["session_id"],
        "student_id": s["student_id"],
        "type": s["type"],
        "mentor_name": s["mentor_name"],
        "start": to_ist_iso(s["start"]),
        "duration_min": s["duration_min"],
        "status": s["status"],
        "summary": s["summary"],
    }


def _in_winter_break(moment: datetime) -> bool:
    d = moment.astimezone(IST).date()
    (start_m, start_d), (end_m, end_d) = WINTER_BREAK
    return (d.month, d.day) >= (start_m, start_d) or (d.month, d.day) <= (end_m, end_d)


# ---------- read tools ----------

def list_students(store: Store, caller: Caller, args: dict) -> dict:
    name = _optional_str(args, "name")
    students = [store.students[s] for s in sorted(caller.student_ids)]
    if name:
        needle = " ".join(name.lower().split())
        students = [s for s in students if needle in s["name"].lower()]
    return {"students": [_student_out(s) for s in students]}


def get_roadmap(store: Store, caller: Caller, args: dict) -> dict:
    sid = resolve_student(store, caller, args.get("student_id"))
    roadmap = store.roadmaps.get(sid)
    if roadmap is None:
        raise ToolError(NOT_FOUND, f"Student {sid} has no roadmap on record yet. Do not guess one; "
                                   "suggest asking their coach.")
    updated = date.fromisoformat(roadmap["updated_at"])
    later_logs = [e for e in store.progress if e["student_id"] == sid and e["date"] > updated]
    goals, notes = [], []
    for g in roadmap["goals"]:
        milestones = []
        for m in g["milestones"]:
            milestones.append({k: m[k] for k in ("milestone_id", "title", "status", "due_date")})
            for e in later_logs:
                if m["title"].lower() in e["text"].lower():
                    notes.append(
                        f"{m['milestone_id']} ('{m['title']}') is marked '{m['status']}' on the roadmap "
                        f"(last updated {roadmap['updated_at']}), but progress log {e['log_id']} on "
                        f"{e['date'].isoformat()} says: \"{e['text']}\". Treat this milestone's status as "
                        "unconfirmed and say so."
                    )
        goals.append({"goal_id": g["goal_id"], "title": g["title"], "milestones": milestones})
    data = {"student_id": sid, "updated_at": roadmap["updated_at"], "goals": goals}
    if notes:
        data["notes"] = notes
    return data


def list_sessions(store: Store, caller: Caller, args: dict) -> dict:
    sid = resolve_student(store, caller, args.get("student_id"))
    status = _optional_str(args, "status")
    if status not in (None, "upcoming", "past"):
        raise ToolError(INVALID_REQUEST, "status must be 'upcoming', 'past', or omitted for all sessions.")
    sessions = sorted((s for s in store.sessions.values() if s["student_id"] == sid),
                      key=lambda s: (s["start"], s["session_id"]))
    if status == "upcoming":   # a cancelled future session is not "upcoming"
        sessions = [s for s in sessions if s["start"] > store.now and s["status"] == "scheduled"]
    elif status == "past":
        sessions = [s for s in sessions if s["start"] <= store.now]

    notes = []
    for s in sessions:
        if s["start"] <= store.now and s["status"] == "scheduled":
            notes.append(f"{s['session_id']}'s start time has passed but it was never marked completed or "
                         "cancelled; whether it took place is unconfirmed.")
        if s["start"] > store.now and s["status"] == "scheduled" and _in_winter_break(s["start"]):
            notes.append(f"{s['session_id']} falls in the winter break (30 Dec - 3 Jan, no sessions). "
                         "It may not go ahead; suggest confirming with the coach.")
    data = {"sessions": [_session_out(s) for s in sessions]}
    if notes:
        data["notes"] = notes
    return data


def get_progress(store: Store, caller: Caller, args: dict) -> dict:
    sid = resolve_student(store, caller, args.get("student_id"))
    start, end = _optional_date(args, "from"), _optional_date(args, "to")
    if start and end and start > end:
        raise ToolError(INVALID_REQUEST, f"'from' ({start}) is after 'to' ({end}).")
    entries = sorted(
        (e for e in store.progress
         if e["student_id"] == sid and (not start or e["date"] >= start) and (not end or e["date"] <= end)),
        key=lambda e: (e["date"], e["log_id"]),
    )
    return {"entries": [{"log_id": e["log_id"], "student_id": e["student_id"],
                         "date": e["date"].isoformat(), "text": e["text"]} for e in entries]}


def search_faqs(store: Store, caller: Caller, args: dict) -> dict:
    query = _required_text(args, "query", max_len=500)
    visible = [f for f in store.faqs if f.get("audience") == "all"
               or (caller.role == "coach" and f.get("audience") == "internal")]
    results = faq_search.search(visible, query)
    data = {"results": [{k: f[k] for k in ("faq_id", "question", "answer", "updated_at")} for f in results]}
    if not results:
        data["message"] = "No FAQ answers this question. Do not guess; offer to escalate to the coach."
    return data


# ---------- action tools ----------

def reschedule_session(store: Store, caller: Caller, args: dict) -> dict:
    raw_id = _optional_str(args, "session_id")
    if raw_id is None:
        raise ToolError(INVALID_REQUEST, "session_id is required, e.g. 'S005'. Use list_sessions to find it.")
    session = store.sessions.get(raw_id.upper())
    if session is None:
        raise ToolError(NOT_FOUND, f"No session with id {raw_id!r}. Use list_sessions to find the right id.")
    if session["student_id"] not in caller.student_ids:
        raise ToolError(FORBIDDEN, "This caller is not allowed to change this session. Do not retry.")

    now, old_start = store.now, session["start"]
    if session["status"] != "scheduled":
        raise ToolError(INVALID_REQUEST, f"Session {session['session_id']} is {session['status']}; "
                                         "only scheduled sessions can be rescheduled.")
    if old_start <= now:
        raise ToolError(INVALID_REQUEST, f"Session {session['session_id']} has already started or passed.")
    if old_start - now < RESCHEDULE_NOTICE:
        raise ToolError(INVALID_REQUEST, "Sessions can only be rescheduled with at least 12 hours' notice, and "
                                         "this one starts sooner. Suggest escalate_to_coach instead.")

    raw_new = _optional_str(args, "new_datetime")
    if raw_new is None:
        raise ToolError(INVALID_REQUEST, "new_datetime is required, e.g. '2026-12-28T17:30:00+05:30'.")
    try:
        new_start = parse_datetime(raw_new)
    except ValueError:
        raise ToolError(INVALID_REQUEST, f"new_datetime {raw_new!r} is not an ISO 8601 date-time such as "
                                         "'2026-12-28T17:30:00+05:30'. Resolve words like 'Thursday' to a "
                                         "date first, and confirm it with the user.")
    new_end = new_start + timedelta(minutes=session["duration_min"])
    local_start, local_end = new_start.astimezone(IST), new_end.astimezone(IST)

    if new_start == old_start:
        raise ToolError(INVALID_REQUEST, "The session is already at that time.")
    if new_start - now < RESCHEDULE_NOTICE:
        raise ToolError(INVALID_REQUEST, "The new time must be at least 12 hours from now.")
    if _in_winter_break(new_start) or _in_winter_break(new_end):
        raise ToolError(INVALID_REQUEST, "There are no sessions from 30 December to 3 January (winter break). "
                                         "Pick another date.")
    if (local_start.date() != local_end.date() or local_start.time() < SESSION_HOURS[0]
            or local_end.time() > SESSION_HOURS[1]):
        raise ToolError(INVALID_REQUEST, "Sessions must start and finish between 08:00 and 21:00 IST.")

    for other in store.sessions.values():
        if other is session or other["status"] != "scheduled":
            continue
        other_end = other["start"] + timedelta(minutes=other["duration_min"])
        if new_start < other_end and other["start"] < new_end:
            if other["student_id"] == session["student_id"]:
                raise ToolError(INVALID_REQUEST, f"That time overlaps the student's session "
                                                 f"{other['session_id']}. Pick another time.")
            if other["mentor_id"] == session["mentor_id"]:
                raise ToolError(INVALID_REQUEST, "The mentor is not available at that time. Pick another time.")

    used = sum(1 for r in store.reschedules if r["student_id"] == session["student_id"]
               and (r["at"].year, r["at"].month) == (now.year, now.month))
    if used >= RESCHEDULES_PER_MONTH:
        raise ToolError(INVALID_REQUEST, f"This student has already rescheduled {used} sessions this month, "
                                         f"the limit is {RESCHEDULES_PER_MONTH}. Suggest escalate_to_coach.")

    session["start"] = new_start
    store.reschedules.append({"student_id": session["student_id"], "at": now})
    store.record_action({
        "action": "reschedule_session", "caller_id": caller.caller_id, "role": caller.role,
        "session_id": session["session_id"], "student_id": session["student_id"],
        "from": to_ist_iso(old_start), "to": to_ist_iso(new_start),
    })
    return {"session": _session_out(session)}


def escalate_to_coach(store: Store, caller: Caller, args: dict) -> dict:
    sid = resolve_student(store, caller, args.get("student_id"))
    reason = _required_text(args, "reason", max_len=100)
    summary = _required_text(args, "summary")
    coach_id = store.students[sid]["coach_id"]
    store.task_count += 1
    task = {"task_id": f"T-{store.task_count:04d}", "student_id": sid, "coach_id": coach_id, "reason": reason}
    store.record_action({"action": "escalate_to_coach", "caller_id": caller.caller_id, "role": caller.role,
                         **task, "summary": summary})
    return {"task": task}


def log_feedback(store: Store, caller: Caller, args: dict) -> dict:
    sid = resolve_student(store, caller, args.get("student_id"))
    text = _required_text(args, "text")
    store.feedback_count += 1
    feedback = {"feedback_id": f"FB-{store.feedback_count:04d}", "student_id": sid}
    store.record_action({"action": "log_feedback", "caller_id": caller.caller_id, "role": caller.role,
                         **feedback, "text": text})
    return {"feedback": feedback}


TOOLS = {f.__name__: f for f in (list_students, get_roadmap, list_sessions, get_progress, search_faqs,
                                 reschedule_session, escalate_to_coach, log_feedback)}


def call_tool(store: Store, tool_name: str, body) -> dict:
    """Validate the envelope, identify the caller, run the tool. Always returns an envelope."""
    try:
        if tool_name not in TOOLS:
            raise ToolError(NOT_FOUND, f"Unknown tool {tool_name!r}. GET /tools lists the available tools.")
        if not isinstance(body, dict):
            raise ToolError(INVALID_REQUEST, "Request body must be a JSON object with caller_id, role and args.")
        args = body.get("args")
        if args is None:
            args = {}
        if not isinstance(args, dict):
            raise ToolError(INVALID_REQUEST, "args must be a JSON object.")
        caller = identify(store, body.get("caller_id"), body.get("role"))
        return {"ok": True, "data": TOOLS[tool_name](store, caller, args)}
    except ToolError as err:
        return err.envelope()
