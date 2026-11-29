from datetime import time

import pytest

from app.intake.convert import (
    CAPACITY_LIMIT,
    EVERY_DAY,
    SLEEP,
    night_minutes,
    propose_constraints,
)
from app.schemas.constraint import ConstraintCreate

FULL = {
    "sleep_time": "23:30",
    "wake_time": "07:00",
    "focus_minutes_per_day": "120",
    "focus_days_per_week": "5",
}


def _by_kind(proposal):
    return {item["kind"]: item for item in proposal.constraints}


def test_full_answers_give_a_sleep_window_and_a_daily_limit():
    items = _by_kind(propose_constraints(FULL))
    assert set(items) == {SLEEP, CAPACITY_LIMIT}
    assert items[SLEEP]["start_time"] == time(23, 30)
    assert items[SLEEP]["end_time"] == time(7, 0)
    assert items[SLEEP]["days_of_week"] == EVERY_DAY
    assert items[CAPACITY_LIMIT]["max_minutes_per_day"] == 120
    assert items[CAPACITY_LIMIT]["days_of_week"] == [0, 1, 2, 3, 4]


def test_every_proposal_is_accepted_by_the_real_constraint_schema():
    for item in propose_constraints(FULL).constraints:
        ConstraintCreate(**item)


def test_no_answers_propose_nothing_and_say_nothing():
    proposal = propose_constraints({})
    assert proposal.constraints == ()
    assert proposal.notes == ()


def test_choosing_monday_onwards_is_said_out_loud():
    notes = propose_constraints(FULL).notes
    assert any("starts from Monday" in note for note in notes)


def test_seven_focus_days_needs_no_note():
    proposal = propose_constraints(FULL | {"focus_days_per_week": "7"})
    assert _by_kind(proposal)[CAPACITY_LIMIT]["days_of_week"] == EVERY_DAY
    assert not any("Monday" in note for note in proposal.notes)


def test_focus_minutes_without_days_cover_the_whole_week():
    answers = {"focus_minutes_per_day": "90"}
    item = _by_kind(propose_constraints(answers))[CAPACITY_LIMIT]
    assert item["days_of_week"] == EVERY_DAY


def test_zero_focus_minutes_propose_no_limit_and_say_why():
    proposal = propose_constraints({"focus_minutes_per_day": "0"})
    assert proposal.constraints == ()
    assert any("0 focused minutes" in note for note in proposal.notes)


def test_focus_days_alone_ask_for_the_minutes():
    proposal = propose_constraints({"focus_days_per_week": "4"})
    assert proposal.constraints == ()
    assert any("focused minutes" in note for note in proposal.notes)


@pytest.mark.parametrize(("given", "missing"), [("sleep_time", "wake"), ("wake_time", "sleep")])
def test_half_a_sleep_window_asks_for_the_other_half(given, missing):
    proposal = propose_constraints({given: "07:00"})
    assert proposal.constraints == ()
    assert any(f"your {missing} time" in note for note in proposal.notes)


def test_the_same_sleep_and_wake_time_is_refused_with_a_note():
    proposal = propose_constraints({"sleep_time": "07:00", "wake_time": "07:00"})
    assert proposal.constraints == ()
    assert any("the same" in note for note in proposal.notes)


@pytest.mark.parametrize(("sleep", "wake"), [("23:00", "01:00"), ("20:00", "11:00")])
def test_an_unlikely_night_is_still_proposed_but_flagged(sleep, wake):
    proposal = propose_constraints({"sleep_time": sleep, "wake_time": wake})
    assert len(proposal.constraints) == 1
    assert any("Check the two times" in note for note in proposal.notes)


def test_a_normal_night_is_not_flagged():
    proposal = propose_constraints({"sleep_time": "23:00", "wake_time": "07:00"})
    assert proposal.notes == ()


@pytest.mark.parametrize(
    "answers",
    [
        {"sleep_time": "late", "wake_time": "07:00"},
        {"sleep_time": "23:00", "wake_time": "early"},
        {"focus_minutes_per_day": "lots"},
        {"focus_minutes_per_day": "5000"},
    ],
)
def test_an_answer_that_cannot_be_read_is_skipped_with_a_note(answers):
    # Answers are validated when saved, but a stored value can predate a catalogue change.
    proposal = propose_constraints(answers)
    assert proposal.constraints == ()
    assert any("could not be read" in note for note in proposal.notes)


@pytest.mark.parametrize(
    ("sleep", "wake", "minutes"),
    [
        ("23:00", "07:00", 480),
        ("00:30", "08:00", 450),
        ("22:00", "05:30", 450),
        ("06:00", "14:00", 480),
    ],
)
def test_night_length_crosses_midnight_correctly(sleep, wake, minutes):
    assert night_minutes(time.fromisoformat(sleep), time.fromisoformat(wake)) == minutes


def test_every_sleep_window_on_a_half_hour_grid_is_valid():
    slots = [time(h, m) for h in range(24) for m in (0, 30)]
    for sleep in slots:
        for wake in slots:
            proposal = propose_constraints(
                {"sleep_time": sleep.isoformat("minutes"), "wake_time": wake.isoformat("minutes")}
            )
            for item in proposal.constraints:
                ConstraintCreate(**item)
            assert (len(proposal.constraints) == 1) is (sleep != wake)


def test_every_focus_minutes_and_days_answer_is_valid():
    for minutes in range(0, 721):
        for days in range(1, 8):
            answers = {"focus_minutes_per_day": str(minutes), "focus_days_per_week": str(days)}
            proposal = propose_constraints(answers)
            for item in proposal.constraints:
                ConstraintCreate(**item)
                assert len(item["days_of_week"]) == days
            assert (len(proposal.constraints) == 1) is (minutes > 0)
