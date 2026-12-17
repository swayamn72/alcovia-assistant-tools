"""Loads the JSON files, cleans the known data problems once, and holds the mutable state.

Nothing here decides who may see what; that lives in access.py. The files in data/
are never written to: /reset simply reloads them.
"""
import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from .errors import INVALID_REQUEST, ToolError

IST = timezone(timedelta(hours=5, minutes=30))


# ---------- parsing helpers ----------

def parse_datetime(value: str) -> datetime:
    """ISO 8601 with offset or 'Z'. A value without an offset is taken as IST (meta.timezone)."""
    text = value.strip()
    # fromisoformat alone accepts arbitrary date/time separators and normalises +02:65.
    if not re.fullmatch(
        r"\d{4}-\d{2}-\d{2}[Tt ]\d{2}:\d{2}(:\d{2}(\.\d{1,6})?)?([Zz]|[+-]\d{2}:[0-5]\d)?",
        text,
    ):
        raise ValueError("Expected an ISO date and time.")
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=IST)
    return parsed


def parse_data_date(value: str) -> date:
    """Dates in the data are ISO, except a few written DD/MM/YYYY (e.g. '17/12/2026')."""
    text = value.strip()
    match = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", text)
    if match:
        day, month, year = (int(g) for g in match.groups())
        return date(year, month, day)
    return date.fromisoformat(text)


def to_ist_iso(moment: datetime) -> str:
    return moment.astimezone(IST).isoformat()


def clean_name(name: str) -> str:
    """' aarav khanna' -> 'Aarav Khanna'. Leaves already-capitalised names alone."""
    collapsed = " ".join(name.split())
    return collapsed if collapsed != collapsed.lower() else collapsed.title()


def blank_to_none(value):
    return value if isinstance(value, str) and value.strip() else None


# ---------- the store ----------

class Store:
    def __init__(self, data_dir: Path, log_path: Path):
        self.data_dir = Path(data_dir)
        self.log_path = Path(log_path)
        self.reset()

    def _load(self, name):
        with open(self.data_dir / name, encoding="utf-8") as fh:
            return json.load(fh)

    def reset(self):
        meta = self._load("meta.json")
        now = parse_datetime(meta["now"]).astimezone(IST)

        students = {}
        for s in self._load("students.json"):
            sid = s["student_id"].strip().upper()
            students[sid] = {
                "student_id": sid,
                "name": clean_name(s["name"]),
                "grade": s["grade"],
                "coach_id": s["coach_id"].strip().upper(),
                "status": s["status"],
                "parent_ids": [p.strip().upper() for p in s["parent_ids"]],
            }
        parents = {
            p["parent_id"].strip().upper(): {
                "parent_id": p["parent_id"].strip().upper(),
                "student_ids": [x.strip().upper() for x in p["student_ids"]],
            }
            for p in self._load("parents.json")
        }
        coaches = {
            c["coach_id"].strip().upper(): {
                "coach_id": c["coach_id"].strip().upper(),
                "student_ids": [x.strip().upper() for x in c["student_ids"]],
            }
            for c in self._load("coaches.json")
        }

        roadmaps = {r["student_id"].strip().upper(): r for r in self._load("roadmaps.json")}

        # sessions.json repeats S057 verbatim: keep the first copy of each id.
        sessions = {}
        for s in self._load("sessions.json"):
            sid = s["session_id"].strip().upper()
            if sid in sessions:
                continue
            sessions[sid] = {
                "session_id": sid,
                "student_id": s["student_id"].strip().upper(),
                "mentor_id": s.get("mentor_id"),
                "mentor_name": s["mentor_name"],
                "type": s["type"],
                "start": parse_datetime(s["start"]),  # some are UTC ('Z'); compare as datetimes
                "duration_min": s["duration_min"],
                "status": s["status"],
                # internal_note is deliberately not kept: no caller may ever receive it.
                "summary": blank_to_none(s.get("summary_for_family")),
            }

        # progress_logs.json mixes 'st003' with 'ST003' and DD/MM/YYYY with ISO dates.
        progress = [
            {
                "log_id": e["log_id"],
                "student_id": e["student_id"].strip().upper(),
                "date": parse_data_date(e["date"]),
                "text": e["text"],
            }
            for e in self._load("progress_logs.json")
        ]

        faqs = _drop_superseded_faqs(self._load("faqs.json"))

        # Keep the live state if any input file failed to load or the log cannot be cleared.
        self.log_path.write_text("", encoding="utf-8")
        self.now = now
        self.students, self.parents, self.coaches = students, parents, coaches
        self.roadmaps, self.sessions, self.progress, self.faqs = roadmaps, sessions, progress, faqs
        self.reschedules = []  # [{"student_id", "at"}] successful reschedules, for the monthly limit
        self.task_count = 0
        self.feedback_count = 0

    def record_action(self, entry: dict):
        line = {"at": self.now.isoformat(), **entry}
        try:
            with self.log_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(line, ensure_ascii=False) + "\n")
        except OSError as exc:
            raise ToolError(INVALID_REQUEST, "Could not record the action. Do not report success.") from exc


def _drop_superseded_faqs(faqs):
    """F002/F017 and F003/F018 ask the same question with different answers.
    Only the most recently updated entry for a question is current; older ones are dropped
    so an outdated policy can never be served."""
    newest = {}
    for faq in faqs:
        question = " ".join(re.findall(r"[a-z0-9]+", faq["question"].lower()))
        key = (faq.get("audience"), question)
        if key not in newest or faq["updated_at"] > newest[key]["updated_at"]:
            newest[key] = faq
    keep = {f["faq_id"] for f in newest.values()}
    return [f for f in faqs if f["faq_id"] in keep]
