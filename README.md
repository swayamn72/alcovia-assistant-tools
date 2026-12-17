# Alcovia assistant: tool layer

The eight tools from the brief, plus `GET /tools` and `POST /reset`. It needs Python 3.10+ and the **standard library only**: nothing to install.

```bash
python3 server.py                                  # http://127.0.0.1:8000  (Windows: python server.py; env PORT / HOST)
python3 -m unittest discover -s tests -t tests     # 78 tests
```

`data/` is never written to. State lives in memory, every successful action is appended to `actions_log.jsonl`, and `POST /reset` reloads the files and empties the log. Every `POST /tools/*` response returns HTTP 200 with the `{ok, data | error}` envelope, including malformed JSON and unknown tools. **Access rules live only in `alcovia_tools/access.py`.** Every response is built from field allow-lists in `tools.py`, never by copying a record.

## What I found in the data
| Finding | Decision |
|---|---|
| `internal_note` has a **prompt injection** (S010) and a "do not share with family" note (S012). | Notes are dropped at load and returned to **no role, coaches included**. Tool output goes straight into an LLM, and S010 shows these notes can carry instructions. Coaches read notes in their own dashboard. Phones, emails, `mentor_id` and `logged_by` are never returned. |
| S057 is duplicated. | Duplicates are removed by id. |
| S007 and S008 are stored in UTC (`Z`). | Times are compared as datetimes and output in IST. S007 (11:30 IST) is upcoming but within 12 h, so it can't be rescheduled. |
| S006 is still `scheduled`, but its date has passed. | Past/upcoming is decided by time. S006 is listed as past with a `notes` caveat and can't be rescheduled. |
| S009 is cancelled and in the future. | It is not in `upcoming`, so it can't be called "the next session". It is still in the full list. |
| S068 is in the winter break (F016). | Flagged in `notes`. |
| F002/F017 and F003/F018 give conflicting policies. | Only the newest entry per question is kept. |
| F020 and F021 are `internal`. | Coaches only. Others get exactly what an unmatched query gets. |
| Logs use `st003` and `DD/MM/YYYY` dates. | Ids are uppercased. Dates are read day-first (`17/12/2026` proves it) and output as ISO. |
| L057 (18 Dec) says ST002's prototype is pending; the roadmap (1 Dec) says done. | The roadmap is returned as stored, plus a `notes` entry saying the status is unconfirmed. |
| ST015 has no roadmap or progress. | `not_found` for the roadmap and `[]` for progress. Nothing is invented. |
| `" aarav khanna"`; C02 has two Aaravs. | Names are trimmed and title-cased. The name filter returns both, so the model must ask which one. |

## Assumptions and decisions
- **Error codes:**
  - `forbidden`: bad identity, or not your student or session.
  - `not_found`: unknown id or missing record.
  - `invalid_request`: bad arguments, or an action that breaks a rule (the message says which).
  - `needs_clarification`: `student_id` omitted when the caller has several students, so the message lists them.
  - `not_found` vs `forbidden` reveals only that an id exists, never any data.
- **`student_id` may be omitted** when the caller has exactly one student: a teen, or a parent with one child. A parent or coach link counts only if it appears in **both** files.
- **Reschedule rules** come from the newest FAQ (F017) and F016:
  - The session must be `scheduled` and ≥12 h away; the new time must also be ≥12 h away.
  - No new time from 30 Dec to 3 Jan.
  - No clash with the student's or the mentor's sessions. The mentor-clash message names no one.
  - At most 3 reschedules per student per calendar month, counted since the last reset.
  - *Assumption:* sessions must fit within 08:00–21:00 IST. Existing ones run 11:30–19:45.
  - A time with no offset is read as IST (`meta.timezone`). Words like "Thursday" are rejected.
- Teens, parents and coaches may all act for students in their scope. Escalations go to the student's own coach. `reason` is free text (≤100 chars), with suggested values in the schema.
- A search with no matching FAQ returns `results: []` plus a "don't guess" message, not an error.
- `notes` (present only when there is a caveat) is the one field added beyond the sample shapes.
- "Now" is `meta.now` (2026-12-21 10:00 IST). The system clock is never used.
