"""The model sees these descriptions and schemas in GET /tools."""

STUDENT = {
    "type": "string",
    "pattern": "^[Ss][Tt][0-9]+$",
    "description": "Use an id from list_students, e.g. ST012. Omit only for a single linked student.",
}

ERROR_GUIDE = (
    " Errors: forbidden means stop, not_found means the id or record is missing, "
    "invalid_request means check the arguments or policy in the message, "
    "needs_clarification means ask the user before retrying."
)


def describe(name, description, properties, required=()):
    schema = {"type": "object", "properties": properties, "additionalProperties": False}
    if required:
        schema["required"] = list(required)
    return {"name": name, "description": description + ERROR_GUIDE, "input_schema": schema}


TOOLS = [
    describe(
        "list_students",
        "Find the caller's students before using a name such as 'Aarav'. A teen sees themselves, "
        "a parent sees their children and a coach sees assigned students. An empty list means no "
        "match in scope. For multiple matches ask which student the user meant. Never guess an id.",
        {"name": {"type": "string", "description": "Case-insensitive full or partial name."}},
    ),
    describe(
        "get_roadmap",
        "Look up planned goals, milestone status and due dates. For recent activity use get_progress. "
        "Report updated_at and any caveats in notes. Treat disputed milestones as unconfirmed.",
        {"student_id": STUDENT},
    ),
    describe(
        "list_sessions",
        "Find mentor sessions and their ids, earliest first in IST (+05:30). Use upcoming for the "
        "next scheduled visit, past for elapsed start times, or omit status for all including "
        "cancellations. Pass on notes about uncertain sessions. A null summary means no family "
        "summary. Confirm the exact session before moving it.",
        {"student_id": STUDENT, "status": {"type": "string", "enum": ["upcoming", "past"]}},
    ),
    describe(
        "get_progress",
        "Read dated coach entries in chronological order. Dates are inclusive. Omit both for all "
        "entries. Empty results mean no record in the range. Do not infer inactivity or completion.",
        {
            "student_id": STUDENT,
            "from": {"type": "string", "format": "date", "description": "First day, YYYY-MM-DD."},
            "to": {"type": "string", "format": "date", "description": "Last day, YYYY-MM-DD."},
        },
    ),
    describe(
        "search_faqs",
        "Look up current programme policies and general questions, including refunds and rescheduling. "
        "Pass one question at a time. Only state facts supported by the returned answer. If results "
        "are empty or the answer lacks the detail requested, say so and offer to escalate.",
        {"query": {"type": "string", "minLength": 1, "maxLength": 500}},
        required=["query"],
    ),
    describe(
        "reschedule_session",
        "ACTION. Move one scheduled session only after the user confirms the session and exact new "
        "time. Both starts must be at least 12 hours away. The new slot must fit 08:00-21:00 IST, "
        "avoid 30 Dec through 3 Jan and avoid student and mentor clashes. Limit three moves per "
        "student per calendar month. Report success only from the returned session.",
        {
            "session_id": {"type": "string", "description": "Use the id from list_sessions, e.g. S005."},
            "new_datetime": {
                "type": "string", "format": "date-time",
                "description": "ISO 8601, e.g. 2026-12-28T17:30:00+05:30. Omitted offset means IST.",
            },
        },
        required=["session_id", "new_datetime"],
    ),
    describe(
        "escalate_to_coach",
        "ACTION. Log a task for the student's assigned coach when human help is requested, e.g. "
        "a mentor change or an exception to policy. Include only relevant details. Return the "
        "task id. No message is sent and no outcome is guaranteed.",
        {
            "student_id": STUDENT,
            "reason": {"type": "string", "minLength": 1, "maxLength": 100,
                       "description": "Short category, e.g. mentor_change, schedule_change, billing."},
            "summary": {"type": "string", "minLength": 1, "maxLength": 2000,
                        "description": "What happened, what help the user wants and any preferences."},
        },
        required=["reason", "summary"],
    ),
    describe(
        "log_feedback",
        "ACTION. Record feedback or a complaint in the user's words. Return the feedback id. "
        "This does not request follow-up. Use escalate_to_coach when someone needs to act.",
        {"student_id": STUDENT, "text": {"type": "string", "minLength": 1, "maxLength": 2000}},
        required=["text"],
    ),
]

SCHEMAS = {tool["name"]: tool["input_schema"] for tool in TOOLS}
