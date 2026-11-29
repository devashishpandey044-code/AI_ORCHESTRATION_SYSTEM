from datetime import time

import pytest
from pydantic import ValidationError

from app.evals.timetable import run_timetable_eval
from app.intake.timetable import (
    TimetableProposal,
    check_timetable,
    mentioned_days,
    mentioned_times,
    sleep_window,
)
from app.schemas.constraint import ConstraintCreate


def _hhmm(found: set[int]) -> list[str]:
    return sorted(f"{m // 60:02d}:{m % 60:02d}" for m in found)


@pytest.mark.parametrize(
    ("quote", "expected"),
    [
        ("9 to 1", ["01:00", "09:00", "13:00", "21:00"]),
        ("10am to 6pm", ["10:00", "18:00"]),
        ("12am to 12pm", ["00:00", "12:00"]),
        ("18:30-19:30", ["18:30", "19:30"]),
        ("9.30 to 11", ["09:30", "11:00", "21:30", "23:00"]),
        ("lunch at noon", ["12:00"]),
        ("until midnight", ["00:00"]),
        ("no times here", []),
        ("room 25", []),
        ("at 9:75", []),
    ],
)
def test_times_are_read_with_every_honest_meaning(quote, expected):
    assert _hhmm(mentioned_times(quote)) == expected


@pytest.mark.parametrize(
    ("quote", "expected"),
    [
        ("on weekdays", {0, 1, 2, 3, 4}),
        ("at weekends", {5, 6}),
        ("every day", set(range(7))),
        ("Mon-Fri", {0, 1, 2, 3, 4}),
        ("monday to wednesday", {0, 1, 2}),
        ("fri to mon", {4, 5, 6, 0}),
        ("Tuesdays and Thursdays", {1, 3}),
        ("THURSDAY", {3}),
        ("no days here", set()),
    ],
)
def test_days_are_read_from_names_groups_and_ranges(quote, expected):
    assert mentioned_days(quote) == expected


def _proposal(*items):
    return TimetableProposal.model_validate({"commitments": list(items)})


def _item(title="Classes", days=(0, 1, 2, 3, 4), start="09:00", end="13:00", evidence=None):
    return {
        "title": title,
        "days_of_week": list(days),
        "start_time": start,
        "end_time": end,
        "evidence": evidence or "Classes 9 to 1 on weekdays",
    }


TEXT = "Classes 9 to 1 on weekdays"


def test_a_kept_commitment_is_a_valid_fixed_commitment():
    checked = check_timetable(_proposal(_item()), TEXT)
    assert len(checked.constraints) == 1
    row = checked.constraints[0]
    ConstraintCreate(**row)
    assert row["kind"] == "fixed_commitment"
    assert row["start_time"] == time(9, 0)
    assert row["days_of_week"] == [0, 1, 2, 3, 4]


def test_every_dropped_commitment_gets_a_note_naming_it():
    checked = check_timetable(_proposal(_item(start="10:00")), TEXT)
    assert checked.constraints == ()
    assert any("'Classes'" in note and "times" in note for note in checked.notes)


def test_a_crossing_commitment_says_how_to_enter_it():
    text = "Night shift 22:00 to 06:00 on Fridays"
    item = _item("Night shift", [4], "22:00", "06:00", text)
    notes = check_timetable(_proposal(item), text).notes
    assert any("two commitments" in note for note in notes)


def test_two_overlapping_commitments_are_both_kept_and_flagged():
    text = "Classes 9 to 1 on weekdays, tutoring 12 to 2 on Monday"
    checked = check_timetable(
        _proposal(
            _item(),
            _item("Tutoring", [0], "12:00", "14:00", "tutoring 12 to 2 on Monday"),
        ),
        text,
    )
    assert len(checked.constraints) == 2
    assert any("overlap on the same day" in note for note in checked.notes)


def test_overlapping_times_on_different_days_are_not_flagged():
    text = "Classes 9 to 1 on weekdays, tutoring 12 to 2 on Saturday"
    checked = check_timetable(
        _proposal(
            _item(),
            _item("Tutoring", [5], "12:00", "14:00", "tutoring 12 to 2 on Saturday"),
        ),
        text,
    )
    assert not any("overlap on the same day" in note for note in checked.notes)


def test_a_reply_with_no_commitments_keeps_nothing_and_says_nothing():
    checked = check_timetable(_proposal(), TEXT)
    assert checked.constraints == ()
    assert checked.notes == ()


@pytest.mark.parametrize(
    "bad",
    [
        {"start_time": "9:00"},
        {"start_time": "25:00"},
        {"days_of_week": []},
        {"days_of_week": [7]},
        {"extra": "field"},
    ],
)
def test_a_malformed_reply_is_rejected_before_it_is_checked(bad):
    with pytest.raises(ValidationError):
        TimetableProposal.model_validate({"commitments": [_item() | bad]})


def test_the_sleep_window_comes_from_the_intake_answers():
    assert sleep_window({"sleep_time": "23:00", "wake_time": "07:00"}) == (time(23), time(7))
    assert sleep_window({"sleep_time": "23:00"}) is None
    assert sleep_window({"sleep_time": "late", "wake_time": "07:00"}) is None
    assert sleep_window({"sleep_time": "07:00", "wake_time": "07:00"}) is None


# --- the eval itself ---

PINNED_GAPS = {
    "gap_count_read_as_time": "Labs=kept",
    "gap_sat_the_verb": "Lectures=kept",
}


def test_the_timetable_eval_gate_passes():
    report = run_timetable_eval()
    assert report.ok
    assert report.sweep_shifts >= 100


def test_the_timetable_gaps_behave_as_pinned():
    assert run_timetable_eval().known_gaps == PINNED_GAPS
