# Alcovia assistant tools

Requires Python 3.10+ and only the standard library. From the repository root, run either command below. Windows users can replace `python3` with `py`.

```sh
python3 server.py     # http://127.0.0.1:8000 (optional HOST and PORT)
python3 -m unittest   # tests use separate action logs
```

`GET /tools` describes all eight tools. POST a [sample request](data/sample_calls.json) to `/tools/<name>`. Check `ok` even on HTTP 200. Startup and `POST /reset` reload `data/` and clear `actions_log.jsonl`. The clock stays at `meta.now` (21 Dec 2026, 10:00 IST).

## Access decisions

The app authenticates callers. Teens see themselves. Parent and coach links must agree in both files. Only a single linked student can be inferred. Otherwise ask for an ID, especially since C02 has two Aaravs.

S010 contains a prompt injection and S012 a private note. The loader drops internal notes and contact details for every role. Only coaches can search internal FAQs.

## Data decisions

- **Sessions** compare actual times, including UTC entries. S057 appears once. Upcoming excludes cancelled S009. Optional `notes` flag overdue S006 and winter-break S068.
- **Progress** normalizes `st003` and day-first dates. L057 says ST002’s prototype is pending. The roadmap preserves its recorded status and flags the conflict. ST015 has no roadmap or progress.
- **FAQs** keep the newest answer per question and audience. F017 and F018 supersede F002 and F003. Keyword matching can miss paraphrases. Ties and unknown topics return no results.

## Action rules

All roles can act within scope. Both the original and proposed start must be at least 12 hours away. I count up to three moves per student in the calendar month of the request. I assume sessions must fit 08:00–21:00 IST. Times without offsets use IST. Moves must avoid student and mentor conflicts and the 30 Dec–3 Jan break.

One lock covers validation, logging and in-memory changes. Actions send no messages.
