from datetime import date, timedelta

import pytest

from app.practices.model import Cadence
from app.practices.progress import LogStatus, progress, streak

D, S = LogStatus.DONE, LogStatus.SKIPPED
TODAY = date(2026, 11, 30)  # a Monday
START = TODAY - timedelta(days=40)


def _logs(pattern: str, end: date = TODAY) -> dict:
    """'d' done, 's' skipped, '.' not logged; the last character is `end`."""
    out = {}
    for i, ch in enumerate(reversed(pattern)):
        day = end - timedelta(days=i)
        if ch == "d":
            out[day] = D
        elif ch == "s":
            out[day] = S
    return out


@pytest.mark.parametrize(
    ("pattern", "expected"),
    [
        ("ddddd", (5, False)),
        ("dd.dd", (4, True)),  # one missed day inside the run is forgiven
        ("dd..d", (1, False)),  # two in a row end it
        ("d.d.d", (2, True)),  # only one miss is forgiven per run
        ("ddddsd", (5, True)),  # a skip counts as a miss, the same as no log
        ("dddd.", (4, False)),  # an unlogged today is not a miss yet
        ("ddd.s", (0, False)),  # a skipped today is logged, so it counts
        ("dddd..", (4, True)),  # yesterday missed: forgiven, run still stands
        ("", (0, False)),
    ],
)
def test_streak_with_one_grace_day(pattern, expected):
    assert streak(Cadence.DAILY, START, _logs(pattern), TODAY) == expected


def test_a_streak_does_not_reach_before_the_practice_started():
    started = TODAY - timedelta(days=2)
    assert streak(Cadence.DAILY, started, _logs("ddddddd"), TODAY) == (3, False)


def test_a_weekly_practice_only_counts_its_own_weekday():
    # Started on a Monday; logs only on Mondays, and days in between are not misses.
    logs = {TODAY - timedelta(weeks=w): D for w in range(4)}
    assert streak(Cadence.WEEKLY, START - timedelta(days=START.weekday()), logs, TODAY)[0] == 4


def test_weekend_days_are_not_misses_for_a_weekday_practice():
    started = TODAY - timedelta(days=14)
    logs = {
        TODAY - timedelta(days=i): D for i in range(14) if (TODAY - timedelta(days=i)).weekday() < 5
    }
    run, grace = streak(Cadence.WEEKDAYS, started, logs, TODAY)
    assert run == len(logs) and grace is False


def test_ready_needs_seventy_percent_of_a_full_window():
    ten_of_fourteen = _logs("dd.dd.dd.dddd.d")
    p = progress(Cadence.DAILY, START, ten_of_fourteen, TODAY)
    assert (p.due_in_window, p.done_in_window, p.full_window) == (14, 10, True)
    assert p.ready is True
    nine = _logs("dd.dd.dd.ddd..d")
    assert progress(Cadence.DAILY, START, nine, TODAY).ready is False


def test_a_practice_newer_than_its_window_is_never_ready_yet():
    started = TODAY - timedelta(days=5)
    p = progress(Cadence.DAILY, started, _logs("dddddd"), TODAY)
    assert p.done_in_window == 6 and p.full_window is False and p.ready is False


def test_the_window_holds_only_due_days_for_weekly_practices():
    monday_start = START - timedelta(days=START.weekday())
    logs = {TODAY - timedelta(weeks=w): D for w in range(3)}
    p = progress(Cadence.WEEKLY, monday_start, logs, TODAY)
    assert p.due_in_window == 4
    assert p.done_in_window == 3
    assert p.ready is True  # 3 of 4 is at least 70%


def test_today_joins_the_window_only_once_logged():
    unlogged = progress(Cadence.DAILY, START, _logs("ddd."), TODAY)
    assert unlogged.days[-1].day == TODAY - timedelta(days=1)
    logged = progress(Cadence.DAILY, START, _logs("ddds"), TODAY)
    assert logged.days[-1].day == TODAY
    assert logged.days[-1].status is S


def test_the_window_is_oldest_first_and_the_right_size():
    p = progress(Cadence.DAILY, START, _logs("d"), TODAY)
    assert len(p.days) == 14
    assert [e.day for e in p.days] == sorted(e.day for e in p.days)
