"""The guide: short steps for everything people do in the portal, by role (app/assets/guide.json).

The Guide page shows it, and the chat answers "how do I…" questions from it, so both always say the same."""

import json
import re
from functools import cache
from pathlib import Path
from typing import Any

from app.models.enums import Role

PATH = Path(__file__).parents[1] / "assets" / "guide.json"
IN_TITLE, IN_WORDS, IN_STEPS = 3, 2, 1
ENOUGH = 2  # one telling word
MORE = 3
_COMMON = frozenset(
    re.findall(
        r"\w+",
        "a about am an and any app are as at be been being by can could do does for from get go has have help "
        "how i if in into is it its make me much my need of on one or our page please portal school see she "
        "should show so some that the their them then there they this to up us use want we what when where "
        "which who why will with would you your ",
    )
)


@cache
def _guide() -> dict[str, Any]:
    return json.loads(PATH.read_text(encoding="utf-8"))


def topics_for(role: Role) -> list[dict]:
    """Their own topics, then the parents' ones for staff and teachers, who may have children here too."""
    own = [t for t in _guide()["topics"] if role in t["roles"]]
    ids = {t["id"] for t in own}
    return own + [t for t in _guide()["topics"] if Role.FAMILY in t["roles"] and t["id"] not in ids]


def guide_for(role: Role) -> dict:
    """What the Guide page shows. The Principal can also read the others' guides, to help them."""
    roles = [Role.PRINCIPAL, Role.MANAGEMENT, Role.TEACHER, Role.FAMILY] if role == Role.PRINCIPAL else [role]
    if role in (Role.TEACHER, Role.MANAGEMENT):
        roles.append(Role.FAMILY)
    return {
        "guides": [
            {
                "role": r,
                "start": [{"page": page, "text": text} for page, text in _guide()["start"][r]],
                "topics": [t for t in _guide()["topics"] if r in t["roles"]],
            }
            for r in roles
        ]
    }


def _stem(word: str) -> str:
    for end in ("ing", "ed", "es", "s"):
        if word.endswith(end) and len(word) - len(end) >= 3:
            return word[: -len(end)].rstrip("e")
    return word.rstrip("e") if len(word) > 3 else word


# In most topics, so they say little about which one is meant.
_VAGUE = {_stem(w) for w in ("child", "children", "kid", "student", "parent")}


def words(text: str) -> set[str]:
    return {_stem(w) for w in re.findall(r"\w+", text.lower()) if w not in _COMMON}


@cache
def _index(topic_id: str) -> tuple[set[str], set[str], set[str]]:
    t = next(t for t in _guide()["topics"] if t["id"] == topic_id)
    return words(t["title"]), words(t["words"]), words(" ".join([*t["steps"], t["tip"] or ""]))


def find(question: str, role: Role) -> list[tuple[int, dict]]:
    """The topics that fit, best first, with their scores. Someone's own topics win over the parents'."""
    asked = words(question)
    found = []
    for n, topic in enumerate(topics_for(role)):
        title, other, steps = _index(topic["id"])
        score = sum(
            IN_STEPS
            if w in _VAGUE and w in title | other | steps
            else IN_TITLE
            if w in title
            else IN_WORDS
            if w in other
            else IN_STEPS
            if w in steps
            else 0
            for w in asked
        )
        if score >= ENOUGH and (asked - _VAGUE) & (title | other):
            closeness = len(asked & title) / len(title)
            found.append((score, role in topic["roles"], closeness, -n, topic))
    found.sort(key=lambda x: x[:4], reverse=True)
    return [(score, topic) for score, _, _, _, topic in found]


def answers(question: str, topic: dict) -> bool:
    """Whether the topic covers most of what was asked. If not, it's only worth suggesting."""
    asked = words(question) - _VAGUE
    return 2 * len(asked & set().union(*_index(topic["id"]))) > len(asked)


def as_text(topic: dict) -> str:
    steps = "\n".join(f"{n}. {step}" for n, step in enumerate(topic["steps"], 1))
    return f"{topic['title']}\n{steps}" + (f"\n{topic['tip']}" if topic["tip"] else "")
