from dataclasses import replace
from datetime import date, timedelta

import pytest

from app.planning.intervals import Interval
from app.planning.scheduler import Schedule
from app.planning.types import BlockKind, DayContext, PlannedBlock
from app.practices.catalogue import PRACTICES, get_practice
from app.practices.model import Cadence, Slot
from app.practices.placement import (
    NEAR_FOCUS,
    SLOT_WINDOW,
    Outcome,
    block_title,
    is_due,
    place_practices,
)

H = 60
AWAKE = Interval(7 * H, 23 * H)
CONTEXT = DayContext(awake=AWAKE, focus_capacity=120)
LECTURES = PlannedBlock(BlockKind.FIXED, "Lectures", Interval(9 * H, 13 * H))
FOCUS = PlannedBlock(BlockKind.TASK, "Revise DSA", Interval(14 * H, 15 * H), task_key="t1")
BREAK = PlannedBlock(BlockKind.BREAK, "Break", Interval(15 * H, 15 * H + 10))
SCHEDULE = Schedule((LECTURES, FOCUS, BREAK), (), 60)


def _place(practices, schedule=SCHEDULE, context=CONTEXT, **kw):
    return place_practices(schedule, context, practices, focus_task_keys={"t1"}, **kw)


def _added(schedule):
    return [b for b in schedule.blocks if b.kind is BlockKind.INTERVENTION]


def _p(slug):
    return get_practice(slug)


def test_nothing_the_planner_placed_is_moved_or_dropped():
    new, _ = _place([_p("pick_three"), _p("hard_stop"), _p("phone_out_of_reach")])
    others = [b for b in new.blocks if b.kind is not BlockKind.INTERVENTION]
    assert sorted(others, key=lambda b: b.interval) == list(SCHEDULE.blocks)
    assert new.unplaced == SCHEDULE.unplaced
    assert new.focus_minutes == SCHEDULE.focus_minutes


def test_every_practice_block_is_awake_and_overlaps_nothing():
    new, results = _place(list(PRACTICES))
    intervals = sorted(b.interval for b in new.blocks)
    for first, second in zip(intervals, intervals[1:], strict=False):
        assert first.end <= second.start, (first, second)
    for block in _added(new):
        assert AWAKE.contains(block.interval)
    placed = [r for r in results if r.interval is not None]
    assert len(placed) == len(_added(new))


def test_each_slot_lands_in_its_part_of_the_day():
    new, results = _place(
        [_p("pick_three"), _p("phone_out_of_reach"), _p("real_break"), _p("hard_stop")]
    )
    where = {r.slug: r for r in results}
    assert all(r.outcome is Outcome.PLANNED for r in results)
    assert where["pick_three"].interval.start < AWAKE.start + SLOT_WINDOW
    before = where["phone_out_of_reach"].interval
    assert before.end == FOCUS.interval.start  # as late as it fits, right before focus
    after = where["real_break"].interval
    assert after.start >= FOCUS.interval.end
    assert after.start <= FOCUS.interval.end + NEAR_FOCUS
    assert where["hard_stop"].interval.start >= AWAKE.end - SLOT_WINDOW


def test_a_focus_slot_without_any_focus_task_still_gets_a_place():
    plain = Schedule((LECTURES,), (), 0)
    _, results = _place([_p("phone_out_of_reach")], schedule=plain)
    assert results[0].outcome is Outcome.PLANNED
    assert results[0].interval is not None


def test_a_full_slot_moves_the_practice_to_the_first_free_gap():
    busy_morning = PlannedBlock(BlockKind.FIXED, "Commute", Interval(AWAKE.start, 9 * H))
    schedule = Schedule((busy_morning, LECTURES), (), 0)
    _, results = _place([_p("pick_three")], schedule=schedule)
    assert results[0].outcome is Outcome.MOVED
    assert results[0].interval.start == 13 * H


def test_no_free_time_means_reported_not_squeezed():
    wall = PlannedBlock(BlockKind.FIXED, "Shift", AWAKE)
    new, results = _place([_p("hard_stop")], schedule=Schedule((wall,), (), 0))
    assert results[0].outcome is Outcome.NO_SPACE
    assert _added(new) == []


def test_focus_practices_respect_the_focus_limit():
    tight = replace(CONTEXT, focus_capacity=70)  # 60 already planned
    _, results = _place([_p("review_an_older_topic")], context=tight)
    assert results[0].outcome is Outcome.OVER_FOCUS_LIMIT
    _, ok = _place([_p("review_an_older_topic")])
    assert ok[0].outcome is Outcome.PLANNED


def test_two_focus_practices_cannot_pass_the_limit_together():
    context = replace(CONTEXT, focus_capacity=60 + 20)  # room for 15 or 10, not both
    _, results = _place(
        [_p("review_an_older_topic"), _p("recall_before_rereading")], context=context
    )
    outcomes = sorted(r.outcome for r in results)
    assert outcomes == sorted([Outcome.PLANNED, Outcome.OVER_FOCUS_LIMIT])


def test_a_low_energy_day_leaves_out_focus_practices_only():
    _, results = _place([_p("three_questions"), _p("same_wake_time")], low_energy=True)
    by = {r.slug: r.outcome for r in results}
    assert by == {"three_questions": Outcome.LOW_ENERGY, "same_wake_time": Outcome.PLANNED}


def test_practice_blocks_have_a_recognisable_title_and_no_task_key():
    new, _ = _place([_p("pick_three")])
    (block,) = _added(new)
    assert block.title == "Practice: Pick today's three"
    assert block.task_key is None


def test_titles_are_unique_so_a_block_maps_back_to_one_practice():
    titles = [block_title(p) for p in PRACTICES]
    assert len(set(titles)) == len(titles)
    assert all(len(t) <= 120 for t in titles)


MON = date(2026, 11, 30)


@pytest.mark.parametrize(
    ("cadence", "offset", "due"),
    [
        (Cadence.DAILY, 0, True),
        (Cadence.DAILY, 6, True),
        (Cadence.WEEKDAYS, 4, True),  # Friday
        (Cadence.WEEKDAYS, 5, False),  # Saturday
        (Cadence.WEEKLY, 7, True),
        (Cadence.WEEKLY, 3, False),
        (Cadence.DAILY, -1, False),  # before it started
    ],
)
def test_when_a_practice_is_due(cadence, offset, due):
    assert is_due(cadence, MON, MON + timedelta(days=offset)) is due


def test_every_slot_has_a_place_in_the_order():
    from app.practices.placement import _ORDER

    assert set(_ORDER) == set(Slot)
