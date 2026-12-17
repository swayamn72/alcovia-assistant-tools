"""The eight tools. Each takes (store, caller, args) and returns the `data` dict or raises ToolError.

Responses are built field by field from whitelists, never by copying a record, so phone
numbers, emails, mentor ids, `logged_by` and mentor internal notes cannot leak.
"""
from datetime import date, datetime, time, timedelta

from . import faq_search
from .access import Caller, assigned_coach, identify, resolve_session, resolve_student
from .catalog import SCHEMAS
from .errors import INVALID_REQUEST, NOT_FOUND, ToolError
from .store import IST, Store, parse_datetime, to_ist_iso

# Policy taken from the newest FAQs (F017 supersedes F002; F016 is the winter break).
RESCHEDULE_NOTICE = timedelta(hours=12)
RESCHEDULES_PER_MONTH = 3
WINTER_BREAK = ((12, 30), (1, 3))           # 30 Dec .. 3 Jan inclusive, IST dates
SESSION_HOURS = (time(8, 0), time(21, 0))   # assumption: sessions start and end within 08:00-21:00 IST


def _arguments(tool_name, args):
    """All eight schemas contain only string fields. Validate before applying any defaults."""
    schema = SCHEMAS[tool_name]
    fields = schema["properties"]
    if not isinstance(args, dict):
        raise ToolError(INVALID_REQUEST, "args must be a JSON object.")
    if args.keys() - fields.keys():
        raise ToolError(INVALID_REQUEST, f"Only these arguments are supported: {', '.join(fields)}.")
    for key in schema.get("required", []):
        if key not in args:
            raise ToolError(INVALID_REQUEST, f"{key} is required.")
    cleaned = {}
    for key, value in args.items():
        spec = fields[key]
        if not isinstance(value, str):
            raise ToolError(INVALID_REQUEST, f"{key} must be a string.")
        try:
            value.encode("utf-8")
        except UnicodeEncodeError:
            raise ToolError(INVALID_REQUEST, f"{key} contains invalid Unicode.")
        if "maxLength" in spec and len(value) > spec["maxLength"]:
            raise ToolError(INVALID_REQUEST, f"{key} exceeds {spec['maxLength']} characters.")
        value = value.strip()
        if not value and key != "name":
            raise ToolError(INVALID_REQUEST, f"{key} must not be empty.")
        if "enum" in spec and value not in spec["enum"]:
            raise ToolError(INVALID_REQUEST, f"{key} must be one of: {', '.join(spec['enum'])}.")
        cleaned[key] = value
    return cleaned


def _optional_date(args, key):
    if key not in args:
        return None
    try:
        parsed = date.fromisoformat(args[key])
        if parsed.isoformat() == args[key]:
            return parsed
    except ValueError:
        pass
    raise ToolError(INVALID_REQUEST, f"{key} must be a valid date in YYYY-MM-DD format.")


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
    name = args.get("name")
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
                # A mention alone does not contradict a status. Only flag explicit pending work.
                text = e["text"].casefold()
                if (m["status"] == "done" and m["title"].casefold() in text
                        and any(phrase in text for phrase in ("still pending", "not submitted", "not done"))):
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
    status = args.get("status")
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
    visible = [faq for faq in store.faqs if caller.can_read_faq(faq)]
    results = faq_search.search(visible, args["query"])
    data = {"results": [{k: f[k] for k in ("faq_id", "question", "answer", "updated_at")} for f in results]}
    if not results:
        data["message"] = "No FAQ answers this question. Do not guess; offer to escalate to the coach."
    return data


# ---------- action tools ----------

def reschedule_session(store: Store, caller: Caller, args: dict) -> dict:
    session = resolve_session(store, caller, args["session_id"])
    now, old_start = store.now, session["start"]
    if session["status"] != "scheduled":
        raise ToolError(INVALID_REQUEST, f"Session {session['session_id']} is {session['status']}; "
                                         "only scheduled sessions can be rescheduled.")
    if old_start <= now:
        raise ToolError(INVALID_REQUEST, f"Session {session['session_id']} has already started or passed.")
    if old_start - now < RESCHEDULE_NOTICE:
        raise ToolError(INVALID_REQUEST, "Sessions can only be rescheduled with at least 12 hours' notice, and "
                                         "this one starts sooner. Suggest escalate_to_coach instead.")

    try:
        new_start = parse_datetime(args["new_datetime"]).astimezone(IST)
        new_end = new_start + timedelta(minutes=session["duration_min"])
    except (ValueError, OverflowError):
        raise ToolError(INVALID_REQUEST, "Confirm a valid ISO date and time, e.g. 2026-12-28T17:30:00+05:30.")

    if new_start == old_start:
        raise ToolError(INVALID_REQUEST, "The session is already at that time.")
    if new_start - now < RESCHEDULE_NOTICE:
        raise ToolError(INVALID_REQUEST, "The new time must be at least 12 hours from now.")
    if _in_winter_break(new_start) or _in_winter_break(new_end):
        raise ToolError(INVALID_REQUEST, "There are no sessions from 30 December to 3 January (winter break). "
                                         "Pick another date.")
    if (new_start.date() != new_end.date() or new_start.time() < SESSION_HOURS[0]
            or new_end.time() > SESSION_HOURS[1]):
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

    store.record_action({
        "action": "reschedule_session", "caller_id": caller.caller_id, "role": caller.role,
        "session_id": session["session_id"], "student_id": session["student_id"],
        "from": to_ist_iso(old_start), "to": to_ist_iso(new_start),
    })
    session["start"] = new_start
    store.reschedules.append({"student_id": session["student_id"], "at": now})
    return {"session": _session_out(session)}


def escalate_to_coach(store: Store, caller: Caller, args: dict) -> dict:
    sid = resolve_student(store, caller, args.get("student_id"))
    task = {"task_id": f"T-{store.task_count + 1:04d}", "student_id": sid,
            "coach_id": assigned_coach(store, sid), "reason": args["reason"]}
    store.record_action({"action": "escalate_to_coach", "caller_id": caller.caller_id, "role": caller.role,
                         **task, "summary": args["summary"]})
    store.task_count += 1
    return {"task": task}


def log_feedback(store: Store, caller: Caller, args: dict) -> dict:
    sid = resolve_student(store, caller, args.get("student_id"))
    feedback = {"feedback_id": f"FB-{store.feedback_count + 1:04d}", "student_id": sid}
    store.record_action({"action": "log_feedback", "caller_id": caller.caller_id, "role": caller.role,
                         **feedback, "text": args["text"]})
    store.feedback_count += 1
    return {"feedback": feedback}


TOOLS = {f.__name__: f for f in (list_students, get_roadmap, list_sessions, get_progress, search_faqs,
                                 reschedule_session, escalate_to_coach, log_feedback)}


def call_tool(store: Store, tool_name: str, body) -> dict:
    """Validate the envelope, identify the caller, run the tool. Always returns an envelope."""
    try:
        if not isinstance(tool_name, str) or tool_name not in TOOLS:
            raise ToolError(NOT_FOUND, "Unknown tool. GET /tools lists the available tools.")
        if not isinstance(body, dict):
            raise ToolError(INVALID_REQUEST, "Request body must be a JSON object with caller_id, role and args.")
        caller = identify(store, body.get("caller_id"), body.get("role"))
        if body.keys() - {"caller_id", "role", "args"}:
            raise ToolError(INVALID_REQUEST, "Use caller_id, role and args. Put tool arguments inside args.")
        args = _arguments(tool_name, body.get("args", {}))
        return {"ok": True, "data": TOOLS[tool_name](store, caller, args)}
    except ToolError as err:
        return err.envelope()
