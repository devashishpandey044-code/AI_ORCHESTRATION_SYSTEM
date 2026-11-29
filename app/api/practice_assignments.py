"""Routes for taking on, pausing, finishing and dropping practices.

The pacing rules decide; a refusal comes back as a 409 whose detail says what to do
instead. Nothing here calls a model: picking among the allowed options with a model's
help comes next, and it will only ever be able to pick from what these rules allow.
"""

import uuid
from datetime import UTC, date, datetime

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.api.deps import CurrentUser, DbSession
from app.db.practice_models import PracticeAssignment
from app.practices.catalogue import get_practice
from app.practices.pacing import MESSAGES, AssignmentStatus
from app.practices.placement import block_title
from app.schemas.practice import (
    AssignIn,
    AssignmentOut,
    AssignmentRecord,
    AssignmentUpdate,
    PracticeOption,
    practice_out,
)
from app.services import practice_assignments as service
from app.services.intake import get_obstacle
from app.services.practice_plan import due_assignments

router = APIRouter(tags=["practices"])


def to_out(row: PracticeAssignment) -> AssignmentOut:
    practice = service.practice_of(row)
    record = AssignmentRecord.model_validate(row)
    return AssignmentOut(
        **record.model_dump(), practice=practice_out(practice) if practice else None
    )


@router.get("/obstacles/{obstacle_id}/practices", response_model=list[PracticeOption])
def practice_options(
    obstacle_id: uuid.UUID, user: CurrentUser, db: DbSession
) -> list[PracticeOption]:
    """The practices that fit this problem, each marked with whether it can start now."""
    obstacle = get_obstacle(db, user.id, obstacle_id)
    if obstacle is None:
        raise HTTPException(404, "Problem not found")
    return [
        PracticeOption(
            practice=practice_out(practice),
            allowed=refusal is None,
            reason=refusal,
            message=MESSAGES[refusal] if refusal is not None else None,
        )
        for practice, refusal in service.options(db, user.id, obstacle)
    ]


@router.post("/assignments", response_model=AssignmentOut, status_code=201)
def assign_practice(payload: AssignIn, user: CurrentUser, db: DbSession) -> AssignmentOut:
    obstacle = get_obstacle(db, user.id, payload.obstacle_id)
    if obstacle is None:
        raise HTTPException(404, "Problem not found")
    practice = get_practice(payload.practice_slug)
    if practice is None:
        raise HTTPException(404, "Practice not found")
    try:
        row = service.assign(db, user.id, obstacle, practice)
    except service.AssignmentError as error:
        raise HTTPException(409, str(error)) from None
    return to_out(row)


@router.get("/assignments", response_model=list[AssignmentOut])
def list_assignments(
    user: CurrentUser, db: DbSession, status: AssignmentStatus | None = None
) -> list[AssignmentOut]:
    return [to_out(row) for row in service.list_assignments(db, user.id, status)]


class DueOut(BaseModel):
    assignment: AssignmentOut
    block_title: str  # the title of this practice's block in the day's plan


@router.get("/assignments/due", response_model=list[DueOut])
def due_today(user: CurrentUser, db: DbSession, day: date | None = None) -> list[DueOut]:
    """The active practices due on a day (today, UTC, by default).

    A plan built for that day contains a block with block_title for each one that fitted.
    """
    when = day or datetime.now(UTC).date()
    return [
        DueOut(assignment=to_out(row), block_title=block_title(practice))
        for row, practice in due_assignments(db, user.id, when)
    ]


@router.patch("/assignments/{assignment_id}", response_model=AssignmentOut)
def update_assignment(
    assignment_id: uuid.UUID, payload: AssignmentUpdate, user: CurrentUser, db: DbSession
) -> AssignmentOut:
    """Pause, resume, complete or drop a practice."""
    row = service.get_assignment(db, user.id, assignment_id)
    if row is None:
        raise HTTPException(404, "Practice not found")
    try:
        row = service.change_status(db, row, payload.status)
    except service.AssignmentError as error:
        raise HTTPException(409, str(error)) from None
    return to_out(row)
