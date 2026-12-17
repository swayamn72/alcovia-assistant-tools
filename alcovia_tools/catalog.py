"""What GET /tools returns: written for the model that decides which tool to call."""

_STUDENT_ID = {
    "type": "string",
    "pattern": "^[Ss][Tt][0-9]+$",
    "description": "Student id such as 'ST012' (not a name). May be omitted only when the caller can act for "
                   "exactly one student (a teen, or a parent with one child). Get ids from list_students.",
}

COMMON = (
    " Every call acts for the logged-in caller (caller_id + role); you cannot widen that by passing other "
    "ids. Errors: forbidden = this caller may not see or change that student/session, so tell the user and "
    "do not retry with other ids; not_found = the id does not exist or the record is missing, so do not "
    "invent it; invalid_request = fix the arguments, or the action breaks a rule explained in the message; "
    "needs_clarification = ask the user the question in the message, then call again."
)

TOOLS = [
    {
        "name": "list_students",
        "description": "List the students the caller can act for: a teen sees only themselves, a parent sees "
                       "their own children, a coach sees their assigned students. Call this first to turn a "
                       "name ('how is Kabir doing?') into a student_id. 'name' is a case-insensitive partial "
                       "match; several students can match (ask the user which one), and an empty list means "
                       "no student of this caller has that name." + COMMON,
        "input_schema": {
            "type": "object",
            "properties": {"name": {"type": "string", "description": "Optional full or partial student name."}},
            "additionalProperties": False,
        },
    },
    {
        "name": "get_roadmap",
        "description": "A student's roadmap: goals, each with milestones (status done / in_progress / "
                       "not_started, and a due_date). Use for 'what's left on the roadmap?'. 'updated_at' is "
                       "when the roadmap was last edited; mention it if it is old. If 'notes' is present, a "
                       "newer progress log contradicts a milestone status: tell the user the status is "
                       "unconfirmed instead of stating it. not_found means the student has no roadmap yet." + COMMON,
        "input_schema": {
            "type": "object",
            "properties": {"student_id": _STUDENT_ID},
            "additionalProperties": False,
        },
    },
    {
        "name": "list_sessions",
        "description": "A student's mentor sessions, sorted by start time (earliest first). Times are ISO 8601 "
                       "in IST (+05:30). status='upcoming' returns only sessions still scheduled after now (the "
                       "first one is the next session; cancelled ones are left out). status='past' returns "
                       "sessions whose start time has passed, whatever their status. Omit status for all "
                       "sessions. 'summary' is the note written for the family, or null. If 'notes' is present, "
                       "pass its caveats on to the user. Use this to find the session_id before "
                       "reschedule_session; 'Thursday's session' means the session whose start date is that "
                       "Thursday." + COMMON,
        "input_schema": {
            "type": "object",
            "properties": {
                "student_id": _STUDENT_ID,
                "status": {"type": "string", "enum": ["upcoming", "past"],
                           "description": "Omit to get all sessions."},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "get_progress",
        "description": "Dated progress entries a coach logged for a student, sorted by date (earliest first). "
                       "'from' and 'to' are inclusive YYYY-MM-DD dates and both optional. An empty list means "
                       "nothing was logged in that range; say so rather than inferring progress." + COMMON,
        "input_schema": {
            "type": "object",
            "properties": {
                "student_id": _STUDENT_ID,
                "from": {"type": "string", "format": "date", "description": "Inclusive start, YYYY-MM-DD."},
                "to": {"type": "string", "format": "date", "description": "Inclusive end, YYYY-MM-DD."},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "search_faqs",
        "description": "Search the programme FAQs (policies, fees, refunds, rescheduling rules, breaks, "
                       "workshops, app, support). Pass the user's question in plain words. Results are best "
                       "match first; answer from the first result and quote its policy, not your own "
                       "knowledge. Only current answers are returned (outdated versions are removed). If "
                       "'results' is empty, no FAQ answers the question: say you don't know and offer to "
                       "escalate to the coach." + COMMON,
        "input_schema": {
            "type": "object",
            "properties": {"query": {"type": "string", "minLength": 1, "description": "The question, in plain words."}},
            "required": ["query"],
            "additionalProperties": False,
        },
    },
    {
        "name": "reschedule_session",
        "description": "ACTION: move one scheduled session to a new time. This really changes the family's and "
                       "mentor's calendar, so only call it after the user has confirmed the exact session and "
                       "the exact new date and time. Rules (refused with invalid_request otherwise): the "
                       "session must be scheduled and start at least 12 hours from now; the new time must be "
                       "at least 12 hours from now, between 08:00 and 21:00 IST, not in the winter break "
                       "(30 Dec - 3 Jan), and must not clash with the student's or mentor's other sessions; a "
                       "student can reschedule at most 3 sessions per calendar month. On success returns the "
                       "updated session." + COMMON,
        "input_schema": {
            "type": "object",
            "properties": {
                "session_id": {"type": "string", "description": "Session id such as 'S005', from list_sessions."},
                "new_datetime": {"type": "string", "format": "date-time",
                                 "description": "New start, ISO 8601 with offset, e.g. '2026-12-28T17:30:00+05:30'. "
                                                "A time without an offset is read as IST."},
            },
            "required": ["session_id", "new_datetime"],
            "additionalProperties": False,
        },
    },
    {
        "name": "escalate_to_coach",
        "description": "ACTION: create a task for the student's own coach (the coach is looked up for you). "
                       "Use when the user needs a human: a mentor change, a request the tools cannot do "
                       "(e.g. a reschedule the rules refuse, a refund or pause), a wellbeing or safety concern, "
                       "or a question no FAQ answers. Nothing is sent to anyone else. Write the summary so the "
                       "coach can act without asking again." + COMMON,
        "input_schema": {
            "type": "object",
            "properties": {
                "student_id": _STUDENT_ID,
                "reason": {"type": "string", "maxLength": 100,
                           "description": "Short snake_case category, e.g. mentor_change, schedule_change, "
                                          "wellbeing, academic_concern, billing, complaint, other."},
                "summary": {"type": "string", "minLength": 1, "maxLength": 2000,
                            "description": "What the user asked for and why, with any preferences they gave."},
            },
            "required": ["reason", "summary"],
            "additionalProperties": False,
        },
    },
    {
        "name": "log_feedback",
        "description": "ACTION: record feedback or a complaint about the programme, a session or a mentor, in "
                       "the user's own words. Use when the user wants to tell Alcovia something, not when they "
                       "need someone to act (use escalate_to_coach for that)." + COMMON,
        "input_schema": {
            "type": "object",
            "properties": {
                "student_id": _STUDENT_ID,
                "text": {"type": "string", "minLength": 1, "maxLength": 2000, "description": "The feedback."},
            },
            "required": ["text"],
            "additionalProperties": False,
        },
    },
]
