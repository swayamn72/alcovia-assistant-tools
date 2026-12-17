"""Conservative keyword search for a small, curated FAQ collection.

Use the same topic vocabulary on questions and queries. Terms such as "session",
"policy" and "coach" provide context but cannot produce a result on their own.
Answers contain incidental mentions of other topics, so never rank by answer text.
"""
import re

# Map alternate wording to words found in FAQ questions. No ids or policy answers here.
ALIASES = {
    "reschedule": "reschedules rescheduled rescheduling postpone rebook",
    "refund": "refunds refundable reimbursement",
    "miss": "misses missing missed skip skipped absent",
    "long": "duration length minutes lasts",
    "change": "switch switching replace changing different",
    "contact": "reach message messaging touch",
    "progress": "tracking tracked",
    "report": "reports",
    "download": "install downloading",
    "workshop": "workshops",
    "pause": "paused pausing freeze",
    "roadmap": "roadmaps milestones milestone",
    "payment": "pay payments paying upi instalments installments emi cards banking",
    "sibling": "siblings brother sister",
    "discount": "discounts",
    "retention": "renewal",
    "break": "winter holiday holidays vacation christmas",
    "data": "privacy protected protection",
    "escalation": "escalations sla",
    "support": "helpdesk",
    "certificate": "certificates certification",
    "university": "college universities",
    "programme": "program alcovia course",
    "mentor": "mentors",
    "session": "sessions appointment appointments",
    "coach": "coaches",
}
CANONICAL = {word: topic for topic, words in ALIASES.items() for word in words.split()}
TOPICS = set(ALIASES) - {"session", "mentor", "coach", "programme"}


def _topics(text):
    words = re.findall(r"[a-z0-9]+", text.lower())
    terms = {CANONICAL.get(word, word) for word in words}
    topics = terms & TOPICS
    if {"money", "back"} <= terms:
        topics.add("refund")
    if {"second", "child"} <= terms:
        topics.add("sibling")
    if "retention" in terms:
        # A retention request must never fall back to a sibling offer.
        return {"retention"}
    if "coach" not in terms:
        topics.discard("contact")
    if terms & {"move", "moving", "moved", "shift", "change"} and terms & {"session", "time", "timing", "date"}:
        topics.discard("change")
        topics.add("reschedule")
    if "mentor" not in terms:
        topics.discard("change")
    if "last" in terms and "how" in terms:
        topics.add("long")
    if "session" in terms and terms & {"notice", "advance"} and "miss" not in terms:
        topics.add("reschedule")
    if not terms & {"session", "mentor", "check"} or topics & {"reschedule", "change"}:
        topics.discard("long")
    if "refund" in topics:
        topics.discard("payment")
    if "whatsapp" in terms and terms & {"hours", "timings", "time", "open", "available"}:
        topics.add("support")
    if "app" in terms and terms & {"link", "get", "find"} and "contact" not in topics:
        topics.add("download")
    if "university" in terms and not terms & {"applications", "application", "apply", "applying", "profile"}:
        topics.discard("university")
    if "report" in topics:
        topics.discard("progress")
    # Restrict overview matches to an actual overview question. "Alcovia" by
    # itself cannot establish that an unrelated question has an answer.
    if "programme" in terms and terms <= {
        "what", "s", "is", "the", "a", "programme", "about", "tell", "me",
        "how", "does", "it", "work", "long", "age", "ages", "for", "who", "last",
    }:
        topics.add("programme")
    return topics


def search(faqs: list, query: str) -> list:
    wanted = _topics(query)
    if not wanted:
        return []
    matches = []
    for faq in faqs:
        topics = _topics(faq["question"])
        overlap = wanted & topics
        if overlap:
            # More matching topics first, then prefer the more specific question.
            matches.append(((len(overlap), len(overlap) / len(topics)), faq))
    matches.sort(key=lambda item: item[0], reverse=True)
    if not matches or (len(matches) > 1 and matches[0][0] == matches[1][0]):
        return []
    return [matches[0][1]]
