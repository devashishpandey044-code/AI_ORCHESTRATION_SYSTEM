"""Turn the structured intake answers into proposed schedule constraints.

No model and no database. A time or a number already means exactly what it says, so a rule
converts it; there is nothing for a model to interpret. The prose answers are a separate
job, with a model and a quote check.

Nothing here is saved. Each proposal has the shape the constraints endpoint accepts, so the
user confirms one by sending it on, after changing whatever they want. Every judgement call
the conversion makes comes back as a note, so it is never silent.
"""

from dataclasses import dataclass
from datetime import time

SLEEP = "sleep"
CAPACITY_LIMIT = "capacity_limit"
EVERY_DAY = list(range(7))

# A window outside these bounds is still proposed, but flagged: it is more likely a typo
# (07:00 for wake, 08:00 for sleep) than a real night.
SHORT_NIGHT_MINUTES = 4 * 60
LONG_NIGHT_MINUTES = 12 * 60


@dataclass(frozen=True)
class Proposal:
    constraints: tuple[dict, ...]
    notes: tuple[str, ...]


def _time(value: str | None) -> time | None:
    if value is None:
        return None
    try:
        return time.fromisoformat(value)
    except ValueError:
        return None


def _int(value: str | None) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except ValueError:
        return None


def night_minutes(sleep: time, wake: time) -> int:
    """Length of the sleep window in minutes, crossing midnight when it needs to."""
    start = sleep.hour * 60 + sleep.minute
    end = wake.hour * 60 + wake.minute
    return (end - start) % (24 * 60)


def _hours_and_minutes(minutes: int) -> str:
    hours, rest = divmod(minutes, 60)
    return f"{hours} hours" + (f" {rest} minutes" if rest else "")


def _sleep(answers: dict[str, str], notes: list[str]) -> dict | None:
    raw_sleep, raw_wake = answers.get("sleep_time"), answers.get("wake_time")
    if raw_sleep is None and raw_wake is None:
        return None
    sleep, wake = _time(raw_sleep), _time(raw_wake)
    if raw_sleep is not None and sleep is None:
        notes.append("Your sleep time could not be read, so no sleep window is proposed.")
        return None
    if raw_wake is not None and wake is None:
        notes.append("Your wake time could not be read, so no sleep window is proposed.")
        return None
    if sleep is None or wake is None:
        missing = "wake" if wake is None else "sleep"
        notes.append(f"Add your {missing} time too and a sleep window will be proposed.")
        return None
    if sleep == wake:
        notes.append("Your sleep and wake times are the same, so no sleep window is proposed.")
        return None
    length = night_minutes(sleep, wake)
    if not SHORT_NIGHT_MINUTES <= length <= LONG_NIGHT_MINUTES:
        notes.append(
            f"That sleep window is {_hours_and_minutes(length)} long. "
            "Check the two times before confirming it."
        )
    return {
        "title": "Sleep",
        "kind": SLEEP,
        "days_of_week": EVERY_DAY,
        "start_time": sleep,
        "end_time": wake,
        "is_hard": True,
    }


def _capacity(answers: dict[str, str], notes: list[str]) -> dict | None:
    raw_minutes, raw_days = answers.get("focus_minutes_per_day"), answers.get("focus_days_per_week")
    if raw_minutes is None:
        if raw_days is not None:
            notes.append(
                "Add how many focused minutes a day you have and a limit will be proposed."
            )
        return None
    minutes = _int(raw_minutes)
    if minutes is None or not 0 <= minutes <= 1440:
        notes.append("Your focused minutes could not be read, so no daily limit is proposed.")
        return None
    if minutes == 0:
        notes.append(
            "You said 0 focused minutes a day, so no daily limit is proposed. "
            "The planner will not schedule focus work until you set one."
        )
        return None

    days = EVERY_DAY
    count = _int(raw_days)
    if count is not None and 1 <= count < 7:
        days = list(range(count))
        notes.append(
            f"You said {count} focus days a week but not which ones, so this starts from "
            "Monday. Change the days before confirming if they are different."
        )
    return {
        "title": "Focused work",
        "kind": CAPACITY_LIMIT,
        "days_of_week": days,
        "max_minutes_per_day": minutes,
        "is_hard": True,
    }


def propose_constraints(answers: dict[str, str]) -> Proposal:
    """Proposed constraints from the intake answers, and a note for every call it made."""
    notes: list[str] = []
    proposed = [item for item in (_sleep(answers, notes), _capacity(answers, notes)) if item]
    return Proposal(constraints=tuple(proposed), notes=tuple(notes))
