"""Database work for the practices a user has taken on.

Every decision comes from app/practices/pacing.py; this module only loads what the rules
need, applies what they allow, and turns a refusal into an error the route can explain.
It must not import app.services.intake, which calls into it when a problem closes.
"""

import uuid
from datetime import UTC, date, datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.db.intake_models import Obstacle
from app.db.practice_models import PracticeAssignment, PracticeLog
from app.practices.catalogue import get_practice, practices_for
from app.practices.model import Practice
from app.practices.pacing import (
    MESSAGES,
    OPEN_STATUSES,
    AssignmentStatus,
    Held,
    Refusal,
    check_assign,
    check_transition,
)

# A history cap, far above honest use, so the table cannot be used as storage.
MAX_ASSIGNMENTS = 200


class AssignmentError(Exception):
    """A change the pacing rules refuse. The route turns this into a 409."""

    def __init__(self, reason: Refusal | None, message: str | None = None) -> None:
        self.reason = reason
        if message is None:
            message = MESSAGES[reason] if reason is not None else "Refused."
        super().__init__(message)


def _today() -> date:
    return datetime.now(UTC).date()


def list_assignments(
    db: Session, user_id: uuid.UUID, status: AssignmentStatus | None = None
) -> list[PracticeAssignment]:
    stmt = select(PracticeAssignment).where(PracticeAssignment.user_id == user_id)
    if status is not None:
        stmt = stmt.where(PracticeAssignment.status == status)
    return list(db.scalars(stmt.order_by(PracticeAssignment.created_at, PracticeAssignment.id)))


def get_assignment(
    db: Session, user_id: uuid.UUID, assignment_id: uuid.UUID
) -> PracticeAssignment | None:
    # Scoped by user id: another user's assignment looks exactly like a missing one.
    return db.scalar(
        select(PracticeAssignment).where(
            PracticeAssignment.id == assignment_id, PracticeAssignment.user_id == user_id
        )
    )


def _held(rows: list[PracticeAssignment]) -> list[Held]:
    return [Held(r.obstacle_id, r.practice_slug, r.status) for r in rows]


def options(
    db: Session, user_id: uuid.UUID, obstacle: Obstacle
) -> list[tuple[Practice, Refusal | None]]:
    """Every practice aimed at this problem's type, each with why it cannot start now."""
    if obstacle.roadblock_type is None:
        return []
    held = _held(list_assignments(db, user_id))
    return [
        (
            p,
            check_assign(
                p,
                obstacle_id=obstacle.id,
                obstacle_status=obstacle.status,
                obstacle_type=obstacle.roadblock_type,
                held=held,
            ),
        )
        for p in practices_for(obstacle.roadblock_type)
    ]


def assign(
    db: Session, user_id: uuid.UUID, obstacle: Obstacle, practice: Practice
) -> PracticeAssignment:
    rows = list_assignments(db, user_id)
    if len(rows) >= MAX_ASSIGNMENTS:
        raise AssignmentError(
            None, "You have reached the limit on saved practices for this demo account."
        )
    refusal = check_assign(
        practice,
        obstacle_id=obstacle.id,
        obstacle_status=obstacle.status,
        obstacle_type=obstacle.roadblock_type,
        held=_held(rows),
    )
    if refusal is not None:
        raise AssignmentError(refusal)
    row = PracticeAssignment(
        user_id=user_id,
        obstacle_id=obstacle.id,
        practice_slug=practice.slug,
        status=AssignmentStatus.ACTIVE,
        started_on=_today(),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def change_status(
    db: Session, row: PracticeAssignment, new: AssignmentStatus
) -> PracticeAssignment:
    obstacle = db.get(Obstacle, row.obstacle_id)
    if obstacle is None:  # the cascade removes assignments with their problem
        raise AssignmentError(Refusal.PROBLEM_CLOSED)
    others = [r for r in list_assignments(db, row.user_id) if r.id != row.id]
    refusal = check_transition(
        row.status, new, obstacle_status=obstacle.status, held_elsewhere=_held(others)
    )
    if refusal is not None:
        raise AssignmentError(refusal)
    row.status = new
    row.ended_on = None if new in OPEN_STATUSES else _today()
    db.commit()
    db.refresh(row)
    return row


def close_for_obstacle(db: Session, obstacle_id: uuid.UUID, *, resolved: bool) -> None:
    """End any open practice for a problem that has just been resolved or dismissed.

    Resolving counts the practice as completed; dismissing drops it. The caller commits.
    """
    final = AssignmentStatus.COMPLETED if resolved else AssignmentStatus.DROPPED
    rows = db.scalars(
        select(PracticeAssignment).where(
            PracticeAssignment.obstacle_id == obstacle_id,
            PracticeAssignment.status.in_(OPEN_STATUSES),
        )
    )
    for row in rows:
        row.status = final
        row.ended_on = _today()


def delete_for_obstacle(db: Session, obstacle_id: uuid.UUID) -> None:
    """Remove a problem's practices, and their logs, with it. The caller commits."""
    ids = list(
        db.scalars(
            select(PracticeAssignment.id).where(PracticeAssignment.obstacle_id == obstacle_id)
        )
    )
    if ids:
        db.execute(delete(PracticeLog).where(PracticeLog.assignment_id.in_(ids)))
    db.execute(delete(PracticeAssignment).where(PracticeAssignment.obstacle_id == obstacle_id))


def practice_of(row: PracticeAssignment) -> Practice | None:
    return get_practice(row.practice_slug)
