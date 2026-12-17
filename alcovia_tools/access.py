"""Every access rule lives here. Tools never decide on their own who may see a student.

- teen:   only themselves
- parent: students linked to them in BOTH parents.json and students.json
- coach:  students assigned to them in BOTH coaches.json and students.json

Identity comes only from caller_id + role (the logged-in app). Nothing in `args` can widen it.
"""
from dataclasses import dataclass

from .errors import FORBIDDEN, INVALID_REQUEST, NEEDS_CLARIFICATION, NOT_FOUND, ToolError
from .store import Store

ROLES = ("teen", "parent", "coach")


@dataclass(frozen=True)
class Caller:
    caller_id: str
    role: str
    student_ids: frozenset[str]

    def can_read_faq(self, faq: dict) -> bool:
        audience = faq.get("audience")
        return audience == "all" or (audience == "internal" and self.role == "coach")


def identify(store: Store, caller_id, role) -> Caller:
    if not isinstance(role, str) or role.strip().lower() not in ROLES:
        raise ToolError(INVALID_REQUEST, "role must be one of: teen, parent, coach.")
    if not isinstance(caller_id, str) or not caller_id.strip():
        raise ToolError(INVALID_REQUEST, "caller_id is required.")
    role = role.strip().lower()
    cid = caller_id.strip().upper()

    if not caller_id.strip().isascii():
        raise ToolError(FORBIDDEN, "Invalid caller identity.")
    if role == "teen" and cid in store.students:
        allowed = {cid}
    elif role == "parent" and cid in store.parents:
        allowed = {
            sid for sid in store.parents[cid]["student_ids"]
            if sid in store.students and cid in store.students[sid]["parent_ids"]
        }
    elif role == "coach" and cid in store.coaches:
        allowed = {
            sid for sid in store.coaches[cid]["student_ids"]
            if sid in store.students and store.students[sid]["coach_id"] == cid
        }
    else:
        raise ToolError(FORBIDDEN, "The caller id and role do not match an account.")
    return Caller(cid, role, frozenset(allowed))


def resolve_student(store: Store, caller: Caller, value) -> str:
    """Turn the student_id argument into a student this caller may act for, or refuse."""
    if value is None:
        if len(caller.student_ids) == 1:
            return next(iter(caller.student_ids))
        if not caller.student_ids:
            raise ToolError(FORBIDDEN, "This caller has no linked students.")
        options = ", ".join(
            f"{store.students[s]['name']} ({s})" for s in sorted(caller.student_ids)
        )
        raise ToolError(
            NEEDS_CLARIFICATION,
            f"Which student? Ask the user, then pass student_id. Students this caller can act for: {options}.",
        )
    if not isinstance(value, str) or not value.strip() or not value.strip().isascii():
        raise ToolError(INVALID_REQUEST, "Use a student_id such as 'ST012' from list_students.")
    sid = value.strip().upper()
    if sid not in store.students:
        raise ToolError(
            NOT_FOUND,
            "Unknown student_id. Use list_students with a name to find the id.",
        )
    if sid not in caller.student_ids:
        raise ToolError(FORBIDDEN, "This caller cannot access that student. Do not retry.")
    return sid


def resolve_session(store: Store, caller: Caller, session_id: str) -> dict:
    """The stored owner decides access, even when a caller knows another session's id."""
    session = store.sessions.get(session_id.upper()) if session_id.isascii() else None
    if session is None:
        raise ToolError(NOT_FOUND, "Unknown session_id. Use list_sessions to find it.")
    if session["student_id"] not in caller.student_ids:
        raise ToolError(FORBIDDEN, "This caller cannot change that session. Do not retry.")
    return session


def assigned_coach(store: Store, student_id: str) -> str:
    """Do not route a family's private summary through a one-sided assignment."""
    coach_id = store.students[student_id]["coach_id"]
    coach = store.coaches.get(coach_id)
    if not coach or student_id not in coach["student_ids"]:
        raise ToolError(NOT_FOUND, "No confirmed coach assignment. Contact programme support.")
    return coach_id
