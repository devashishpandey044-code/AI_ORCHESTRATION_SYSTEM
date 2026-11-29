import uuid
from datetime import date, timedelta

import pytest

from app.practices.model import Cadence, LogStatus
from app.practices.pacing import AssignmentStatus
from app.practices.stats import MAX_WEEKS, Held, build, counts_on

D, S = LogStatus.DONE, LogStatus.SKIPPED
TODAY = date(2026, 11, 30)  # a Monday
A = AssignmentStatus
PROBLEM = uuid.uuid4()


def _held(
    slug="p",
    cadence=Cadence.DAILY,
    status=A.ACTIVE,
    started=TODAY - timedelta(days=20),
    ended=None,
    obstacle=PROBLEM,
):
    return Held(uuid.uuid4(), obstacle, slug, slug.title(), cadence, status, started, ended)


def _days(*offsets, status=D):
    return {TODAY - timedelta(days=o): status for o in offsets}


def test_today_counts_only_once_logged():
    h = _held()
    assert counts_on(h, {}, TODAY, TODAY) is False
    assert counts_on(h, _days(0), TODAY, TODAY) is True
    assert counts_on(h, {}, TODAY - timedelta(days=1), TODAY) is True


def test_days_outside_the_practice_do_not_count():
    h = _held(started=TODAY - timedelta(days=5), ended=TODAY - timedelta(days=2))
    assert counts_on(h, {}, TODAY - timedelta(days=6), TODAY) is False  # before start
    assert counts_on(h, {}, TODAY - timedelta(days=1), TODAY) is False  # after end
    assert counts_on(h, {}, TODAY - timedelta(days=3), TODAY) is True


def test_a_paused_practice_only_counts_logged_days():
    h = _held(status=A.PAUSED)
    assert counts_on(h, {}, TODAY - timedelta(days=3), TODAY) is False
    assert counts_on(h, _days(3, status=S), TODAY - timedelta(days=3), TODAY) is True


def test_weekly_practices_are_due_once_a_week():
    h = _held(cadence=Cadence.WEEKLY, started=TODAY - timedelta(weeks=3))  # Mondays
    stats = build([h], {h.id: {}}, TODAY, weeks=4)
    assert [w.due for w in stats.weeks] == [1, 1, 1, 0]  # this Monday is today, unlogged


def test_the_heatmap_counts_done_and_skipped_per_day():
    a, b = _held("a"), _held("b")
    logs = {a.id: _days(1, 2), b.id: {**_days(1), **_days(2, status=S)}}
    stats = build([a, b], logs, TODAY, weeks=2)
    by_day = {c.day: c for c in stats.days}
    one, two = by_day[TODAY - timedelta(days=1)], by_day[TODAY - timedelta(days=2)]
    assert (one.due, one.done, one.skipped, one.rate) == (2, 2, 0, 1.0)
    assert (two.due, two.done, two.skipped, two.rate) == (2, 1, 1, 0.5)
    assert by_day[TODAY].due == 0  # nothing logged today yet
    assert stats.days[0].day.weekday() == 0  # the grid starts on a Monday


def test_weekly_rates_overall_and_per_practice():
    h = _held(started=TODAY - timedelta(days=14))
    logs = {h.id: _days(*range(1, 8))}  # every day of last week
    stats = build([h], logs, TODAY, weeks=3)
    assert [(w.due, w.done) for w in stats.weeks] == [(7, 0), (7, 7), (0, 0)]
    assert stats.weeks[1].rate == 1.0 and stats.weeks[2].rate is None
    (series,) = stats.practices
    assert [w.done for w in series.weeks] == [0, 7, 0]
    assert (series.due_total, series.done_total) == (14, 7)


def test_problem_progress_groups_practices_and_counts_what_stuck():
    other = uuid.uuid4()
    done = _held(
        "a",
        status=A.COMPLETED,
        started=TODAY - timedelta(days=30),
        ended=TODAY - timedelta(days=10),
    )
    active = _held("b")
    elsewhere = _held("c", obstacle=other)
    stats = build([done, active, elsewhere], {}, TODAY)
    by_problem = {p.obstacle_id: p for p in stats.problems}
    assert len(by_problem[PROBLEM].practices) == 2
    assert by_problem[PROBLEM].completed == 1
    assert len(by_problem[other].practices) == 1
    assert stats.summary.completed == 1


def test_full_days_streak_needs_every_due_practice_done():
    a, b = _held("a"), _held("b")
    logs = {a.id: _days(1, 2, 3, 4), b.id: _days(1, 2, 4)}  # b missed day 3
    assert build([a, b], logs, TODAY).summary.full_days_streak == 2


def test_summary_numbers():
    h = _held(started=TODAY - timedelta(days=14))
    logs = {h.id: {**_days(*range(1, 8)), **_days(0)}}
    s = build([h], logs, TODAY, weeks=4).summary
    assert (s.this_week.due, s.this_week.done) == (1, 1)  # today, logged
    assert (s.last_week.due, s.last_week.done) == (7, 7)
    assert s.best_week.rate == 1.0
    assert s.done_total == 8 and s.due_total == 15


def test_no_practices_gives_empty_but_valid_stats():
    stats = build([], {}, TODAY)
    assert stats.practices == () and stats.problems == ()
    assert all(c.due == 0 for c in stats.days)
    assert stats.summary.best_week is None and stats.summary.full_days_streak == 0


@pytest.mark.parametrize(("asked", "got"), [(0, 1), (4, 4), (500, MAX_WEEKS)])
def test_the_window_is_clamped(asked, got):
    assert len(build([], {}, TODAY, weeks=asked).weeks) == got
