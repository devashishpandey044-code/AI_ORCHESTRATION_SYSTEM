"""What a practice is, and the rules every practice in the catalogue must follow.

A practice is one small thing to do on a given day, aimed at one kind of problem. Each one
is backed by a method from app/methods/library, so its evidence, its "skip it if" warnings
and any escalation note come from a method a person has reviewed, not from the practice.

Pure code: no database, no model, no FastAPI. validate() takes the method library as an
argument, so the tests can break one rule at a time against a library they control.
"""

import enum
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from app.methods.schema import Method
from app.methods.taxonomy import SENSITIVE, RoadblockType

_SLUG = re.compile(r"^[a-z][a-z0-9_]{2,59}$")

MAX_MINUTES = 30  # a practice is a small daily action, not a study session
SENSITIVE_MAX_MINUTES = 15


class Slot(enum.StrEnum):
    """Where in the day a practice belongs. The planner uses this to place it."""

    MORNING = "morning"
    BEFORE_FOCUS = "before_focus"  # just before the first focus block
    AFTER_FOCUS = "after_focus"  # just after a focus block
    EVENING = "evening"
    ANYTIME = "anytime"


class Cadence(enum.StrEnum):
    DAILY = "daily"
    WEEKDAYS = "weekdays"
    WEEKLY = "weekly"


class Level(enum.IntEnum):
    STARTER = 1  # small enough to do on a bad day
    STEP_UP = 2  # offered only after its starter has become routine


class LogStatus(enum.StrEnum):
    """What the user logged for a practice on a day."""

    DONE = "done"
    SKIPPED = "skipped"


class CatalogueError(ValueError):
    """The catalogue breaks a rule. The message names every practice that does."""


@dataclass(frozen=True, slots=True)
class Practice:
    slug: str
    method: str  # slug of the method in app/methods/library that backs this practice
    title: str  # short: it becomes the block title in the day's plan
    action: str  # what to do, in one or two plain sentences
    done_when: str  # what counts as done, so logging is a yes or a no
    minutes: int
    targets: tuple[RoadblockType, ...]
    slot: Slot
    cadence: Cadence = Cadence.DAILY
    level: Level = Level.STARTER
    after: str | None = None  # for a step-up: the starter it builds on
    counts_as_focus: bool = False  # True when it uses up part of the daily focus limit


def _text(p: Practice, name: str, value: str, low: int, high: int) -> list[str]:
    n = len(value.strip())
    if n < low or n > high:
        return [f"{p.slug}: {name} must be {low} to {high} characters, not {n}"]
    if value != value.strip():
        return [f"{p.slug}: {name} has leading or trailing spaces"]
    return []


def _one(p: Practice, methods: dict[str, Method]) -> list[str]:
    """The rules a single practice must follow on its own."""
    problems: list[str] = []
    if not _SLUG.match(p.slug):
        problems.append(f"{p.slug!r}: slug must be lowercase letters, digits and underscores")
    problems += _text(p, "title", p.title, 3, 60)
    problems += _text(p, "action", p.action, 20, 240)
    problems += _text(p, "done_when", p.done_when, 10, 160)
    if not 1 <= p.minutes <= MAX_MINUTES:
        problems.append(f"{p.slug}: minutes must be 1 to {MAX_MINUTES}, not {p.minutes}")

    if not p.targets:
        problems.append(f"{p.slug}: needs at least one target")
    if len(set(p.targets)) != len(p.targets):
        problems.append(f"{p.slug}: targets must not repeat")

    method = methods.get(p.method)
    if method is None:
        problems.append(f"{p.slug}: method {p.method!r} is not in the method library")
    else:
        # A practice may only claim a problem type its method is meant for.
        extra = sorted(t.value for t in set(p.targets) - set(method.targets))
        if extra:
            problems.append(f"{p.slug}: method {p.method} does not target {', '.join(extra)}")

    if SENSITIVE & set(p.targets):
        # Tiredness and strain get gentle, short practices, never more focus work, and
        # only from a method that says when to look for help beyond the app.
        if p.counts_as_focus:
            problems.append(f"{p.slug}: a practice for low energy or burnout cannot add focus work")
        if p.minutes > SENSITIVE_MAX_MINUTES:
            problems.append(
                f"{p.slug}: a practice for low energy or burnout is at most "
                f"{SENSITIVE_MAX_MINUTES} minutes"
            )
        if method is not None and not method.escalation_note:
            problems.append(f"{p.slug}: method {p.method} has no escalation note")

    if p.level is Level.STARTER and p.after is not None:
        problems.append(f"{p.slug}: a starter practice cannot come after another")
    if p.level is Level.STEP_UP and p.after is None:
        problems.append(f"{p.slug}: a step-up practice must name the starter it comes after")
    return problems


def validate(practices: Sequence[Practice], library: Iterable[Method]) -> list[str]:
    """Every rule the catalogue breaks, as plain sentences. An empty list means it is valid."""
    methods = {m.slug: m for m in library}
    problems: list[str] = []
    seen: set[str] = set()
    for p in practices:
        if p.slug in seen:
            problems.append(f"{p.slug}: duplicate slug")
        seen.add(p.slug)
        problems += _one(p, methods)

    by_slug = {p.slug: p for p in practices}
    for p in practices:
        if p.after is None:
            continue
        first = by_slug.get(p.after)
        if first is None:
            problems.append(f"{p.slug}: comes after {p.after!r}, which is not in the catalogue")
        elif first.level is not Level.STARTER:
            problems.append(f"{p.slug}: comes after {first.slug}, which is not a starter")
        elif not set(first.targets) & set(p.targets):
            problems.append(f"{p.slug}: shares no target with {first.slug}, which it comes after")

    # Every problem type the library can help with needs a starter, or a classified
    # problem of that type would have nothing to begin with.
    covered = {t for p in practices if p.level is Level.STARTER for t in p.targets}
    for kind in sorted({t for m in methods.values() for t in m.targets}):
        if kind not in covered:
            problems.append(f"no starter practice for {kind.value}")
    return problems
