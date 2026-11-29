"""How a practice is going, from the days the user logged. Pure: no database.

Three figures, all counted over due days only (a weekly practice is not "missed" on the six
days it is not due):

- the window: how many of the recent due days were done. Daily and weekday practices look
  back 14 days, weekly ones 28, so every window holds a handful of chances.
- the streak: due days done in a row, counting back from the latest. One missed day inside
  a streak is forgiven, so a single bad day does not wipe out a good run; a second one ends
  it. Today does not count against anything until it has been logged.
- ready: done on at least 70% of the due days of a full window. That is the signal that the
  practice has stuck and its step-up can open. It is only a signal: the user completes the
  practice, nothing completes on its own.
"""

import math
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta

from app.practices.model import Cadence, LogStatus
from app.practices.placement import is_due

WINDOW_DAYS = {Cadence.DAILY: 14, Cadence.WEEKDAYS: 14, Cadence.WEEKLY: 28}
READY_SHARE = 0.7
GRACE_DAYS = 1


@dataclass(frozen=True)
class DayEntry:
    day: date
    due: bool
    status: LogStatus | None  # None: not logged


@dataclass(frozen=True)
class Progress:
    days: tuple[DayEntry, ...]  # the window, oldest first
    due_in_window: int
    done_in_window: int
    streak: int
    grace_used: bool  # the current streak has already used its forgiven day
    full_window: bool  # the practice has been running for a whole window
    ready: bool


def _window_end(today: date, logs: Mapping[date, LogStatus]) -> date:
    # An unlogged today is not a miss yet: the window ends yesterday until it is logged.
    return today if today in logs else today - timedelta(days=1)


def streak(
    cadence: Cadence, started_on: date, logs: Mapping[date, LogStatus], today: date
) -> tuple[int, bool]:
    """(due days done in a row up to the latest, whether the forgiven day was used).

    One pass backwards over due days. A miss is held as pending; if an earlier day was
    done, the miss was inside the run and is forgiven. A second miss ends the run.
    """
    count, grace_used, pending = 0, False, False
    day = _window_end(today, logs)
    while day >= started_on:
        if is_due(cadence, started_on, day):
            if logs.get(day) is LogStatus.DONE:
                count += 1
                if pending:
                    grace_used, pending = True, False
            elif pending or grace_used or GRACE_DAYS == 0:
                break
            else:
                pending = True
        day -= timedelta(days=1)
    return count, grace_used


def progress(
    cadence: Cadence, started_on: date, logs: Mapping[date, LogStatus], today: date
) -> Progress:
    size = WINDOW_DAYS[cadence]
    end = _window_end(today, logs)
    start = end - timedelta(days=size - 1)
    days = tuple(
        DayEntry(d, is_due(cadence, started_on, d), logs.get(d))
        for d in (start + timedelta(days=i) for i in range(size))
    )
    due = sum(1 for e in days if e.due)
    done = sum(1 for e in days if e.due and e.status is LogStatus.DONE)
    full = started_on <= start
    run, grace = streak(cadence, started_on, logs, today)
    ready = full and due > 0 and done >= math.ceil(READY_SHARE * due)
    return Progress(days, due, done, run, grace, full, ready)
