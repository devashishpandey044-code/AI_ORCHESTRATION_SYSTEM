"""Add the user's due practices to a day's plan once the planner has built it.

The planner itself is untouched: it places the user's tasks as before, and this adds the
active practices that are due that day into the time left over, through the pure rules in
app/practices/placement.py.
"""

import uuid
from dataclasses import replace
from datetime import date

from sqlalchemy.orm import Session

from app.db.practice_models import PracticeAssignment
from app.planning.fallback import DayPlan
from app.planning.types import Effort
from app.practices.catalogue import get_practice
from app.practices.model import Practice
from app.practices.pacing import AssignmentStatus
from app.practices.placement import Placement, is_due, place_practices
from app.services.practice_assignments import list_assignments


def due_assignments(
    db: Session, user_id: uuid.UUID, day: date
) -> list[tuple[PracticeAssignment, Practice]]:
    """Active practices due on day, in the order they were taken on."""
    due = []
    for row in list_assignments(db, user_id, AssignmentStatus.ACTIVE):
        practice = get_practice(row.practice_slug)
        if practice is not None and is_due(practice.cadence, row.started_on, day):
            due.append((row, practice))
    return due


def add_practices(
    db: Session, user_id: uuid.UUID, day: date, plan: DayPlan, *, low_energy: bool
) -> tuple[DayPlan, list[Placement]]:
    """The plan with due practices added, and what happened to each one."""
    practices = [practice for _, practice in due_assignments(db, user_id, day)]
    if not practices:
        return plan, []
    focus_keys = {task.key for task in plan.tasks if task.effort is Effort.FOCUS}
    schedule, results = place_practices(
        plan.schedule,
        plan.context,
        practices,
        focus_task_keys=focus_keys,
        low_energy=low_energy,
    )
    return replace(plan, schedule=schedule), results
