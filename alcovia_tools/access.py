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
    student_ids: frozenset


def identify(store: Store, caller_id, role) -> Caller:
    if not isinstance(role, str) or role.strip().lower() not in ROLES:
        raise ToolError(INVALID_REQUEST, "role must be one of: teen, parent, coach.")
    if not isinstance(caller_id, str) or not caller_id.strip():
        raise ToolError(INVALID_REQUEST, "caller_id is required.")
    role = role.strip().lower()
    cid = caller_id.strip().upper()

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
        raise ToolError(FORBIDDEN, f"No {role} account with id {caller_id!r}. The caller identity is not valid.")
    return Caller(cid, role, frozenset(allowed))


def resolve_student(store: Store, caller: Caller, value) -> str:
    """Turn the student_id argument into a student this caller may act for, or refuse."""
    if value is None or (isinstance(value, str) and not value.strip()):
        if len(caller.student_ids) == 1:
            return next(iter(caller.student_ids))
        options = ", ".join(
            f"{store.students[s]['name']} ({s})" for s in sorted(caller.student_ids)
        ) or "none"
        raise ToolError(
            NEEDS_CLARIFICATION,
            f"Which student? Ask the user, then pass student_id. Students this caller can act for: {options}.",
        )
    if not isinstance(value, str):
        raise ToolError(INVALID_REQUEST, "student_id must be a string such as 'ST012'.")
    sid = value.strip().upper()
    if sid not in store.students:
        raise ToolError(
            NOT_FOUND,
            f"No student with id {value!r}. student_id looks like 'ST012'; "
            "use list_students (optionally with name) to find it.",
        )
    if sid not in caller.student_ids:
        raise ToolError(FORBIDDEN, f"This caller is not allowed to see or act for student {sid}. Do not retry.")
    return sid
