"""The numbers behind the motivation charts. Pure: no database, no model.

Everything is counted over due days, the same way the progress card counts them, so a
weekly practice never shows six "misses" a week and a paused practice is not punished:

- a day is due for a practice if the practice was running that day (from its start to its
  end, or to today) and its cadence makes it due
- a practice that is paused right now only counts the days it was actually logged, because
  the app does not keep a history of when pauses began
- today only counts once something has been logged for it, so the charts never show a
  "miss" for a day that is not over

From that come four views: a day-by-day heatmap, a week-by-week done rate (overall and per
practice), progress per problem, and a few headline numbers.
"""

import uuid
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from app.practices.model import Cadence, LogStatus
from app.practices.pacing import AssignmentStatus
from app.practices.placement import is_due
from app.practices.progress import streak

DEFAULT_WEEKS = 12
MAX_WEEKS = 26


@dataclass(frozen=True)
class Held:
    """One practice the user has taken on, with just what the numbers need."""

    id: uuid.UUID
    obstacle_id: uuid.UUID
    slug: str
    title: str
    cadence: Cadence
    status: AssignmentStatus
    started_on: date
    ended_on: date | None


@dataclass(frozen=True)
class DayCell:
    day: date
    due: int
    done: int
    skipped: int

    @property
    def rate(self) -> float | None:
        return None if self.due == 0 else self.done / self.due


@dataclass(frozen=True)
class WeekPoint:
    week_start: date  # a Monday
    due: int
    done: int

    @property
    def rate(self) -> float | None:
        return None if self.due == 0 else self.done / self.due


@dataclass(frozen=True)
class PracticeSeries:
    held: Held
    weeks: tuple[WeekPoint, ...]
    due_total: int
    done_total: int
    streak: int


@dataclass(frozen=True)
class ProblemProgress:
    obstacle_id: uuid.UUID
    practices: tuple[PracticeSeries, ...]
    completed: int  # practices that stuck
    due_total: int
    done_total: int


@dataclass(frozen=True)
class Summary:
    done_total: int
    due_total: int
    this_week: WeekPoint
    last_week: WeekPoint
    best_week: WeekPoint | None
    full_days_streak: int  # days in a row on which every due practice was done
    completed: int


@dataclass(frozen=True)
class Stats:
    start: date
    end: date
    days: tuple[DayCell, ...]
    weeks: tuple[WeekPoint, ...]
    practices: tuple[PracticeSeries, ...]
    problems: tuple[ProblemProgress, ...]
    summary: Summary


def counts_on(held: Held, logs: Mapping[date, LogStatus], day: date, today: date) -> bool:
    """Whether this day is a due day for this practice, as far as the charts are concerned."""
    if day > today or (day == today and day not in logs):
        return False
    if day < held.started_on or (held.ended_on is not None and day > held.ended_on):
        return False
    if not is_due(held.cadence, held.started_on, day):
        return False
    if held.status is AssignmentStatus.PAUSED:
        return day in logs
    return True


def _monday(day: date) -> date:
    return day - timedelta(days=day.weekday())


def _week_points(
    pairs: Iterable[tuple[Held, Mapping[date, LogStatus]]], mondays: Sequence[date], today: date
) -> tuple[WeekPoint, ...]:
    pairs = list(pairs)
    points = []
    for monday in mondays:
        due = done = 0
        for offset in range(7):
            day = monday + timedelta(days=offset)
            for held, logs in pairs:
                if counts_on(held, logs, day, today):
                    due += 1
                    done += logs.get(day) is LogStatus.DONE
        points.append(WeekPoint(monday, due, done))
    return tuple(points)


def _full_days_streak(cells: Sequence[DayCell]) -> int:
    """Days in a row, back from the latest, where every due practice was done.

    Days with nothing due neither count nor break the run.
    """
    run = 0
    for cell in reversed(cells):
        if cell.due == 0:
            continue
        if cell.done < cell.due:
            break
        run += 1
    return run


def build(
    held: Sequence[Held],
    logs: Mapping[uuid.UUID, Mapping[date, LogStatus]],
    today: date,
    weeks: int = DEFAULT_WEEKS,
) -> Stats:
    weeks = max(1, min(weeks, MAX_WEEKS))
    end = today
    first_monday = _monday(today) - timedelta(weeks=weeks - 1)
    start = first_monday
    mondays = [first_monday + timedelta(weeks=i) for i in range(weeks)]
    pairs = [(h, logs.get(h.id, {})) for h in held]

    days = []
    day = start
    while day <= end:
        due = done = skipped = 0
        for h, h_logs in pairs:
            if counts_on(h, h_logs, day, today):
                due += 1
                status = h_logs.get(day)
                done += status is LogStatus.DONE
                skipped += status is LogStatus.SKIPPED
        days.append(DayCell(day, due, done, skipped))
        day += timedelta(days=1)

    series = []
    for h, h_logs in pairs:
        points = _week_points([(h, h_logs)], mondays, today)
        all_days = [
            d
            for d in (
                h.started_on + timedelta(days=i) for i in range((today - h.started_on).days + 1)
            )
            if counts_on(h, h_logs, d, today)
        ]
        run = 0
        if h.status in (AssignmentStatus.ACTIVE, AssignmentStatus.PAUSED):
            run = streak(h.cadence, h.started_on, h_logs, today)[0]
        series.append(
            PracticeSeries(
                held=h,
                weeks=points,
                due_total=len(all_days),
                done_total=sum(1 for d in all_days if h_logs.get(d) is LogStatus.DONE),
                streak=run,
            )
        )

    by_problem: dict[uuid.UUID, list[PracticeSeries]] = {}
    for s in series:
        by_problem.setdefault(s.held.obstacle_id, []).append(s)
    problems = tuple(
        ProblemProgress(
            obstacle_id=oid,
            practices=tuple(items),
            completed=sum(1 for s in items if s.held.status is AssignmentStatus.COMPLETED),
            due_total=sum(s.due_total for s in items),
            done_total=sum(s.done_total for s in items),
        )
        for oid, items in by_problem.items()
    )

    overall = _week_points(pairs, mondays, today)
    with_due = [w for w in overall if w.due > 0]
    best = max(with_due, key=lambda w: (w.rate, w.week_start)) if with_due else None
    summary = Summary(
        done_total=sum(s.done_total for s in series),
        due_total=sum(s.due_total for s in series),
        this_week=overall[-1],
        last_week=overall[-2]
        if len(overall) > 1
        else WeekPoint(mondays[0] - timedelta(weeks=1), 0, 0),
        best_week=best,
        full_days_streak=_full_days_streak(days),
        completed=sum(1 for h in held if h.status is AssignmentStatus.COMPLETED),
    )
    return Stats(start, end, tuple(days), overall, tuple(series), problems, summary)
