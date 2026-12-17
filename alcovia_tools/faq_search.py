"""Small keyword search over FAQs. Deterministic and explainable on purpose.

A query only matches when it shares a meaningful word with an FAQ: "how do I ..."
alone matches nothing, so an unrelated question gets no results instead of a guess.
"""
import re

STOPWORDS = set("""
a an the is are was were be been am do does did can could will would should shall may might must
i me my we our you your he she it they them his her its their this that these those there here
what when where which who whom why how whether if then than so to of in on at for from by with about
into as and or but not no any some get got have has had want need please tell know let much many
""".split())

# Words people use that the FAQ text phrases differently.
SYNONYMS = {
    "program": "programme", "holiday": "break", "holidays": "break", "vacation": "break",
    "christmas": "break", "fee": "payment", "fees": "payment", "pay": "payment",
    "price": "payment", "cost": "payment", "emi": "instalments", "money": "refund",
    "move": "reschedule", "postpone": "reschedule", "rebook": "reschedule",
    "duration": "long", "minutes": "long", "skip": "miss", "missed": "miss", "absent": "miss",
    "privacy": "protected", "install": "download", "college": "university",
    "brother": "sibling", "sister": "sibling", "pause": "paused",
}

# Words in many questions; they help a match but should not decide it on their own.
GENERIC = {"programme", "session", "mentor", "coach", "student"}


def _stem(word: str) -> str:
    for suffix in ("ing", "ed", "es", "s"):
        if len(word) > 4 and word.endswith(suffix):
            return word[: -len(suffix)]
    return word


def tokens(text: str) -> set:
    out = set()
    for raw in re.findall(r"[a-z0-9]+", text.lower()):
        if raw in STOPWORDS:
            continue
        out.add(_stem(SYNONYMS.get(raw, raw)))
    return out


def search(faqs: list, query: str, limit: int = 3) -> list:
    wanted = tokens(query)
    scored = []
    for faq in faqs:
        q_tokens = tokens(faq["question"])
        q_hits = wanted & q_tokens
        a_hits = (wanted & tokens(faq["answer"] + " " + faq.get("category", ""))) - q_hits
        score = sum(1 if w in GENERIC else 3 for w in q_hits) + len(a_hits)
        if q_hits or len(a_hits) >= 2:
            coverage = len(q_hits) / max(len(q_tokens), 1)  # tie-break: the more specific question wins
            scored.append((score, coverage, faq))
    if not scored:
        return []
    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
    best = scored[0][0]
    return [faq for score, _, faq in scored if score * 2 >= best][:limit]
