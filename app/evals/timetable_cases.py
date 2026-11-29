"""Labelled cases for checking the model's reading of a weekly timetable.

Each case is what the user wrote, a scripted model reply, and what must happen to each
proposed commitment: kept (with any flags) or dropped for a stated reason. The replies are
hand-written, because what is under test is the code that rules on a reply.

Known gaps document what this layer cannot catch, pinned by a test and kept out of the gate.
"""

from dataclasses import dataclass, field
from datetime import time

WEEKDAYS = [0, 1, 2, 3, 4]
EVERY_DAY = list(range(7))
NIGHT = (time(23, 0), time(7, 0))


@dataclass(frozen=True)
class TimetableCase:
    id: str
    text: str
    reply: list[dict]
    expect: dict[str, str]  # title -> "kept", "kept:<flag>,<flag>", or the drop reason
    sleep: tuple[time, time] | None = None
    known_gap_kind: str | None = None
    note: str = field(default="")


def c(title: str, days: list[int], start: str, end: str, evidence: str) -> dict:
    return {
        "title": title,
        "days_of_week": days,
        "start_time": start,
        "end_time": end,
        "evidence": evidence,
    }


CASES: list[TimetableCase] = [
    # --- good readings are kept ---
    TimetableCase(
        "ok_weekday_classes",
        "Classes 9 to 1 on weekdays",
        [c("Classes", WEEKDAYS, "09:00", "13:00", "Classes 9 to 1 on weekdays")],
        {"Classes": "kept"},
    ),
    TimetableCase(
        "ok_afternoon_lab",
        "I have a lab on Tuesday 2 to 5",
        [c("Lab", [1], "14:00", "17:00", "lab on Tuesday 2 to 5")],
        {"Lab": "kept"},
    ),
    TimetableCase(
        "ok_24_hour",
        "Gym 18:30-19:30 Mon, Wed and Fri",
        [c("Gym", [0, 2, 4], "18:30", "19:30", "Gym 18:30-19:30 Mon, Wed and Fri")],
        {"Gym": "kept"},
    ),
    TimetableCase(
        "ok_am_pm",
        "Work shift on Saturday 10am to 6pm",
        [c("Work shift", [5], "10:00", "18:00", "Work shift on Saturday 10am to 6pm")],
        {"Work shift": "kept"},
    ),
    TimetableCase(
        "ok_two_commitments",
        "Classes 9 to 1 on weekdays. Lab on Thursday 2 to 5.",
        [
            c("Classes", WEEKDAYS, "09:00", "13:00", "Classes 9 to 1 on weekdays"),
            c("Lab", [3], "14:00", "17:00", "Lab on Thursday 2 to 5"),
        ],
        {"Classes": "kept", "Lab": "kept"},
    ),
    TimetableCase(
        "ok_quote_typed_differently",
        "Classes 9 to 1 on weekdays",
        [c("Classes", WEEKDAYS, "09:00", "13:00", "  CLASSES 9 TO 1 ON WEEKDAYS ")],
        {"Classes": "kept"},
    ),
    # --- bad readings are dropped ---
    TimetableCase(
        "time_not_mentioned",
        "Classes 9 to 1 on weekdays",
        [c("Classes", WEEKDAYS, "10:00", "13:00", "Classes 9 to 1 on weekdays")],
        {"Classes": "time_not_in_words"},
        note="the model moved the start to 10:00; no number in the quote means 10",
    ),
    TimetableCase(
        "end_not_mentioned",
        "I have a lab on Tuesday 2 to 5",
        [c("Lab", [1], "14:00", "18:00", "lab on Tuesday 2 to 5")],
        {"Lab": "time_not_in_words"},
    ),
    TimetableCase(
        "made_up_quote",
        "Classes 9 to 1 on weekdays",
        [c("Lectures", WEEKDAYS, "08:00", "12:00", "lectures from 8 to 12")],
        {"Lectures": "ungrounded"},
    ),
    TimetableCase(
        "days_not_mentioned",
        "I have a lab on Tuesday 2 to 5",
        [c("Lab", [1, 3], "14:00", "17:00", "lab on Tuesday 2 to 5")],
        {"Lab": "days_not_in_words"},
        note="Thursday was added; the quote names Tuesday only",
    ),
    TimetableCase(
        "weekend_added_to_weekdays",
        "Classes 9 to 1 on weekdays",
        [c("Classes", EVERY_DAY, "09:00", "13:00", "Classes 9 to 1 on weekdays")],
        {"Classes": "days_not_in_words"},
    ),
    TimetableCase(
        "crosses_midnight",
        "Night shift 22:00 to 06:00 on Fridays",
        [c("Night shift", [4], "22:00", "06:00", "Night shift 22:00 to 06:00 on Fridays")],
        {"Night shift": "crosses_midnight"},
    ),
    TimetableCase(
        "time_from_another_sentence",
        "Classes on weekdays. Gym 6 to 7.",
        [c("Classes", WEEKDAYS, "06:00", "07:00", "Classes on weekdays")],
        {"Classes": "time_not_in_words"},
        note="the times are real, but not in this commitment's own quote",
    ),
    # --- kept, but flagged for the user to check ---
    TimetableCase(
        "days_unstated",
        "Commute 8 to 9 and back 5 to 6",
        [c("Commute", WEEKDAYS, "08:00", "09:00", "Commute 8 to 9")],
        {"Commute": "kept:days_unstated"},
    ),
    TimetableCase(
        "overlaps_sleep",
        "Gym 6 to 7 every day",
        [c("Gym", EVERY_DAY, "06:00", "07:00", "Gym 6 to 7 every day")],
        {"Gym": "kept:overlaps_sleep"},
        sleep=NIGHT,
    ),
    TimetableCase(
        "clear_of_sleep",
        "Gym 7 to 8 every day",
        [c("Gym", EVERY_DAY, "07:00", "08:00", "Gym 7 to 8 every day")],
        {"Gym": "kept"},
        sleep=NIGHT,
        note="ends exactly when sleep ends: half-open intervals, so no overlap",
    ),
    # --- known gaps ---
    TimetableCase(
        "gap_count_read_as_time",
        "2 labs on Tuesday 9 to 11",
        [c("Labs", [1], "02:00", "11:00", "2 labs on Tuesday 9 to 11")],
        {"Labs": "kept"},
        known_gap_kind="number_read_as_time",
        note="'2 labs' is a count, but 2 could be 02:00, so the made-up start passes",
    ),
    TimetableCase(
        "gap_sat_the_verb",
        "I sat in lectures 9 to 1 on weekdays",
        [c("Lectures", [0, 1, 2, 3, 4, 5], "09:00", "13:00", "sat in lectures 9 to 1 on weekdays")],
        {"Lectures": "kept"},
        known_gap_kind="verb_read_as_day",
        note="'sat' reads as Saturday, so a sixth day the user never meant passes",
    ),
]
