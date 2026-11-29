"""Check a model's reading of the weekly timetable before any of it reaches a plan.

Pure: no database, no model call. The model reads "Classes 9 to 1 on weekdays" and proposes
a commitment; this module decides whether that commitment may be shown to the user.

A wrong time quietly corrupts every plan built on it, so each commitment must earn its place:

1. Its quote must be in the user's own words.
2. Both of its times must be mentioned in that quote. A bare "9" allows 09:00 or 21:00,
   because "9 to 1" really is ambiguous; a time no number in the quote could mean is not.
3. Its days must be named in that quote, when the quote names any days at all.
4. It must not cross midnight, which a fixed commitment cannot do here.

Two problems are flagged rather than refused, because they may be true: a commitment that
overlaps the sleep window, and two commitments that overlap each other.
"""

import re
from dataclasses import dataclass
from datetime import time
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from app.intake.scope import normalise

FIXED_COMMITMENT = "fixed_commitment"
DAY = 24 * 60

_HHMM = r"^([01]\d|2[0-3]):[0-5]\d$"


class ProposedCommitment(BaseModel):
    """One commitment as the model proposes it. Nothing here is trusted yet."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    title: str = Field(min_length=1, max_length=100)
    days_of_week: list[Annotated[int, Field(ge=0, le=6)]] = Field(min_length=1, max_length=7)
    start_time: str = Field(pattern=_HHMM)
    end_time: str = Field(pattern=_HHMM)
    evidence: str = Field(min_length=1, max_length=300)  # the user's own words


class TimetableProposal(BaseModel):
    """What the model is asked to return."""

    model_config = ConfigDict(extra="forbid")

    commitments: list[ProposedCommitment] = Field(default_factory=list, max_length=20)


# --- reading times and days out of a quote ---

_TIME = re.compile(
    r"(?<![\d:.])(\d{1,2})(?:[:.](\d{2}))?\s*(a\.?m\.?|p\.?m\.?)?(?![\d:])", re.IGNORECASE
)
_WORD_TIMES = {"noon": {12 * 60}, "midday": {12 * 60}, "midnight": {0}}


def mentioned_times(quote: str) -> set[int]:
    """Every time of day, in minutes after midnight, that the quote could be naming."""
    text = normalise(quote)
    found: set[int] = set()
    for word, minutes in _WORD_TIMES.items():
        if re.search(rf"\b{word}\b", text):
            found |= minutes
    for match in _TIME.finditer(text):
        hour, minute = int(match.group(1)), int(match.group(2) or 0)
        suffix = (match.group(3) or "").replace(".", "")
        if minute > 59:
            continue
        if suffix in ("am", "pm"):
            if not 1 <= hour <= 12:
                continue
            hour = hour % 12 + (12 if suffix == "pm" else 0)
            found.add(hour * 60 + minute)
        elif hour > 23:
            continue
        elif hour == 0 or hour >= 13:
            found.add(hour * 60 + minute)
        else:
            # "9 to 1" is genuinely ambiguous, so either reading is allowed.
            found.add(hour * 60 + minute)
            found.add(((hour + 12) % 24) * 60 + minute)
    return found


_DAY_WORD = (
    r"(monday|mon|tuesday|tues|tue|wednesday|wed|thursday|thurs|thur|thu"
    r"|friday|fri|saturday|sat|sunday|sun)s?"
)
_DAY_INDEX = {
    "mon": 0,
    "tue": 1,
    "wed": 2,
    "thu": 3,
    "fri": 4,
    "sat": 5,
    "sun": 6,
}
_RANGE = re.compile(rf"\b{_DAY_WORD}\s*(?:-|–|to|through|till|until)\s*{_DAY_WORD}\b")
_SINGLE = re.compile(rf"\b{_DAY_WORD}\b")
_GROUPS = (
    (re.compile(r"\bweek\s?days?\b"), {0, 1, 2, 3, 4}),
    (re.compile(r"\bweekends?\b"), {5, 6}),
    (re.compile(r"\b(?:every\s?day|daily|all\s+week|each\s+day)\b"), set(range(7))),
)


def _index(word: str) -> int:
    return _DAY_INDEX[word[:3]]


def mentioned_days(quote: str) -> set[int]:
    """Every day of the week the quote names, 0 for Monday to 6 for Sunday."""
    text = normalise(quote)
    found: set[int] = set()
    for pattern, days in _GROUPS:
        if pattern.search(text):
            found |= days
    for match in _RANGE.finditer(text):
        first, last = _index(match.group(1)), _index(match.group(2))
        span = (last - first) % 7
        found |= {(first + step) % 7 for step in range(span + 1)}
    for match in _SINGLE.finditer(text):
        found.add(_index(match.group(1)))
    return found


# --- the verdict on each proposed commitment ---


@dataclass(frozen=True)
class Verdict:
    title: str
    kept: bool
    reason: str  # "kept", or why it was dropped
    flags: tuple[str, ...] = ()


@dataclass(frozen=True)
class Checked:
    constraints: tuple[dict, ...]
    notes: tuple[str, ...]
    verdicts: tuple[Verdict, ...]


def _minutes(value: str) -> int:
    hour, minute = value.split(":")
    return int(hour) * 60 + int(minute)


def _sleep_ranges(sleep: tuple[time, time]) -> list[tuple[int, int]]:
    start = sleep[0].hour * 60 + sleep[0].minute
    end = sleep[1].hour * 60 + sleep[1].minute
    return [(start, end)] if start < end else [(start, DAY), (0, end)]


def _overlaps(a: tuple[int, int], b: tuple[int, int]) -> bool:
    return a[0] < b[1] and b[0] < a[1]


def is_grounded(evidence: str, own_words: str) -> bool:
    quote = normalise(evidence)
    return bool(quote) and quote in normalise(own_words)


def _verdict(item: ProposedCommitment, own_words: str) -> Verdict:
    if not is_grounded(item.evidence, own_words):
        return Verdict(item.title, False, "ungrounded")
    times = mentioned_times(item.evidence)
    if _minutes(item.start_time) not in times or _minutes(item.end_time) not in times:
        return Verdict(item.title, False, "time_not_in_words")
    days = mentioned_days(item.evidence)
    if days and not set(item.days_of_week) <= days:
        return Verdict(item.title, False, "days_not_in_words")
    if _minutes(item.start_time) >= _minutes(item.end_time):
        return Verdict(item.title, False, "crosses_midnight")
    return Verdict(item.title, True, "kept", () if days else ("days_unstated",))


_DROP_NOTES = {
    "ungrounded": "'{title}' was left out: its wording is not in what you wrote.",
    "time_not_in_words": "'{title}' was left out: its times are not in what you wrote.",
    "days_not_in_words": "'{title}' was left out: its days are not the ones you wrote.",
    "crosses_midnight": (
        "'{title}' runs past midnight, which a fixed commitment cannot do. "
        "Add it as two commitments, one each side of midnight."
    ),
}


def check_timetable(
    proposal: TimetableProposal, own_words: str, sleep: tuple[time, time] | None = None
) -> Checked:
    """Which proposed commitments may be shown to the user, and why each of the rest was not."""
    verdicts: list[Verdict] = []
    kept: list[ProposedCommitment] = []
    notes: list[str] = []
    for item in proposal.commitments:
        verdict = _verdict(item, own_words)
        if not verdict.kept:
            notes.append(_DROP_NOTES[verdict.reason].format(title=item.title))
            verdicts.append(verdict)
            continue
        flags = list(verdict.flags)
        span = (_minutes(item.start_time), _minutes(item.end_time))
        if sleep is not None and any(_overlaps(span, r) for r in _sleep_ranges(sleep)):
            flags.append("overlaps_sleep")
            notes.append(f"'{item.title}' overlaps the sleep window you gave. Check one of them.")
        if "days_unstated" in flags:
            notes.append(f"'{item.title}' does not say which days. Check them before confirming.")
        verdicts.append(Verdict(item.title, True, "kept", tuple(flags)))
        kept.append(item)

    for i, first in enumerate(kept):
        for second in kept[i + 1 :]:
            shared = set(first.days_of_week) & set(second.days_of_week)
            a = (_minutes(first.start_time), _minutes(first.end_time))
            b = (_minutes(second.start_time), _minutes(second.end_time))
            if shared and _overlaps(a, b):
                notes.append(
                    f"'{first.title}' and '{second.title}' overlap on the same day. "
                    "Check their times."
                )

    constraints = tuple(
        {
            "title": item.title,
            "kind": FIXED_COMMITMENT,
            "days_of_week": sorted(set(item.days_of_week)),
            "start_time": time.fromisoformat(item.start_time),
            "end_time": time.fromisoformat(item.end_time),
            "is_hard": True,
        }
        for item in kept
    )
    return Checked(constraints=constraints, notes=tuple(notes), verdicts=tuple(verdicts))


def sleep_window(answers: dict[str, str]) -> tuple[time, time] | None:
    """The sleep window from the intake answers, when both times are there and readable."""
    try:
        sleep = time.fromisoformat(answers["sleep_time"])
        wake = time.fromisoformat(answers["wake_time"])
    except (KeyError, ValueError):
        return None
    return None if sleep == wake else (sleep, wake)
