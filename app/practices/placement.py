"""Put the day's practices into a built schedule, each in the part of the day it belongs.

Pure: no database. It runs after the planner has placed the user's own tasks, and it only
adds blocks: nothing the planner placed is moved, shortened or dropped. Each practice
becomes an INTERVENTION block, which the plan validator already accepts as long as it is
inside waking hours and overlaps nothing, and both are guaranteed here.

Where each slot looks first:

- morning:      the first three hours after waking
- before_focus: the hour just before the first focus task, as late as it fits
- after_focus:  the hour just after the first focus task (and its break)
- evening:      the last three hours before sleep
- anytime:      the whole waking day

A practice that does not fit its slot goes in the first free gap of the day instead, and
is marked as moved. One that fits nowhere is reported, never squeezed in. A practice that
counts as focus work must also fit under the day's focus limit, together with the focus
tasks already planned, and is left out on a low-energy day.
"""

import enum
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date

from app.planning.intervals import Interval, subtract
from app.planning.scheduler import Schedule
from app.planning.types import BlockKind, DayContext, PlannedBlock
from app.practices.model import Cadence, Practice, Slot

SLOT_WINDOW = 180  # minutes: how far into the morning or evening a slot reaches
NEAR_FOCUS = 60  # minutes: how close to a focus task "before" and "after" mean
TITLE_PREFIX = "Practice: "

_ORDER = {
    Slot.MORNING: 0,
    Slot.BEFORE_FOCUS: 1,
    Slot.AFTER_FOCUS: 2,
    Slot.ANYTIME: 3,
    Slot.EVENING: 4,
}


class Outcome(enum.StrEnum):
    PLANNED = "planned"  # in its slot
    MOVED = "moved"  # its slot was full, so it went in the first free gap of the day
    NO_SPACE = "no_space"  # no free gap long enough anywhere today
    OVER_FOCUS_LIMIT = "over_focus_limit"  # would take the day past its focus limit
    LOW_ENERGY = "low_energy"  # focus practice left out on a low-energy day


@dataclass(frozen=True)
class Placement:
    slug: str
    outcome: Outcome
    interval: Interval | None = None


def is_due(cadence: Cadence, started_on: date, day: date) -> bool:
    """Whether a practice taken on on started_on is due on day."""
    if day < started_on:
        return False
    if cadence is Cadence.WEEKDAYS:
        return day.weekday() < 5
    if cadence is Cadence.WEEKLY:
        return day.weekday() == started_on.weekday()
    return True


def block_title(practice: Practice) -> str:
    return TITLE_PREFIX + practice.title


def _window(slot: Slot, awake: Interval, focus: list[PlannedBlock]) -> tuple[int, int, bool]:
    """(start, end, latest) for a slot. latest=True places at the end of the window."""
    a, b = awake.start, awake.end
    if slot is Slot.MORNING:
        return a, min(b, a + SLOT_WINDOW), False
    if slot is Slot.EVENING:
        return max(a, b - SLOT_WINDOW), b, False
    if slot is Slot.BEFORE_FOCUS and focus:
        start = focus[0].interval.start
        return max(a, start - NEAR_FOCUS), start, True
    if slot is Slot.AFTER_FOCUS and focus:
        end = focus[0].interval.end
        return end, min(b, end + NEAR_FOCUS + 30), False
    return a, b, False  # anytime, or a focus slot on a day with no focus task


def _fit(start: int, end: int, busy: list[Interval], minutes: int, latest: bool) -> Interval | None:
    if end - start < minutes:
        return None
    gaps = [g for g in subtract(Interval(start, end), busy) if g.length >= minutes]
    if not gaps:
        return None
    if latest:
        return Interval(gaps[-1].end - minutes, gaps[-1].end)
    return Interval(gaps[0].start, gaps[0].start + minutes)


def place_practices(
    schedule: Schedule,
    context: DayContext,
    practices: Sequence[Practice],
    *,
    focus_task_keys: Iterable[str],
    low_energy: bool = False,
) -> tuple[Schedule, list[Placement]]:
    """The schedule with practice blocks added, and what happened to each practice."""
    keys = set(focus_task_keys)
    focus = sorted(
        (b for b in schedule.blocks if b.kind is BlockKind.TASK and b.task_key in keys),
        key=lambda b: b.interval,
    )
    busy = [b.interval for b in schedule.blocks]
    focus_used = schedule.focus_minutes
    added: list[PlannedBlock] = []
    results: list[Placement] = []

    order = sorted(enumerate(practices), key=lambda item: (_ORDER[item[1].slot], item[0]))
    for _, p in order:
        if p.counts_as_focus and low_energy:
            results.append(Placement(p.slug, Outcome.LOW_ENERGY))
            continue
        if p.counts_as_focus and focus_used + p.minutes > context.focus_capacity:
            results.append(Placement(p.slug, Outcome.OVER_FOCUS_LIMIT))
            continue
        start, end, latest = _window(p.slot, context.awake, focus)
        interval = _fit(start, end, busy, p.minutes, latest)
        outcome = Outcome.PLANNED
        if interval is None:
            interval = _fit(context.awake.start, context.awake.end, busy, p.minutes, False)
            outcome = Outcome.MOVED
        if interval is None:
            results.append(Placement(p.slug, Outcome.NO_SPACE))
            continue
        added.append(PlannedBlock(BlockKind.INTERVENTION, block_title(p), interval))
        busy.append(interval)
        if p.counts_as_focus:
            focus_used += p.minutes
        results.append(Placement(p.slug, outcome, interval))

    if not added:
        return schedule, results
    blocks = tuple(sorted([*schedule.blocks, *added], key=lambda b: b.interval))
    # The validator counts focus minutes from task blocks only, so the schedule's own figure
    # is left as it was; practice focus minutes were checked against the limit above.
    return type(schedule)(blocks, schedule.unplaced, schedule.focus_minutes), results
