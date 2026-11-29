"""Proposed schedule constraints from the intake answers. Read only.

Nothing is saved here and no model is called. Each proposal has exactly the shape
POST /constraints accepts, so the user confirms one by sending it there, after changing
whatever they want. The conversion itself is pure and lives in app/intake/convert.py.
"""

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import select

from app.api.deps import CurrentUser, DbSession
from app.db.models import ConstraintKind, ScheduleConstraint
from app.intake.convert import propose_constraints
from app.schemas.constraint import ConstraintCreate
from app.services import intake as intake_service

router = APIRouter(prefix="/intake", tags=["intake"])

_LABELS = {
    ConstraintKind.SLEEP: "sleep",
    ConstraintKind.CAPACITY_LIMIT: "daily focus limit",
}


class ConstraintProposalOut(BaseModel):
    constraints: list[ConstraintCreate]
    notes: list[str]


@router.get("/constraints", response_model=ConstraintProposalOut)
def propose_from_intake(user: CurrentUser, db: DbSession) -> ConstraintProposalOut:
    """What the intake answers would add to the schedule, with a note for every judgement."""
    answers = {row.question_key: row.value for row in intake_service.list_answers(db, user.id)}
    proposal = propose_constraints(answers)
    existing = set(
        db.scalars(
            select(ScheduleConstraint.kind).where(
                ScheduleConstraint.user_id == user.id, ScheduleConstraint.active.is_(True)
            )
        )
    )
    notes = list(proposal.notes)
    items: list[ConstraintCreate] = []
    for raw in proposal.constraints:
        item = ConstraintCreate(**raw)
        if item.kind in existing:
            label = _LABELS.get(item.kind, item.kind.value)
            notes.append(
                f"You already have an active {label} constraint, so confirming this one would "
                "add a second. Edit the existing one instead if you prefer."
            )
        items.append(item)
    return ConstraintProposalOut(constraints=items, notes=notes)
