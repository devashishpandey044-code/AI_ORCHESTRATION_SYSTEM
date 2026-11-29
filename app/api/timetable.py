"""Propose fixed commitments from the weekly timetable answer. Nothing is saved here.

The model reads the timetable; app/intake/timetable.py drops anything whose quote, times or
days are not in the user's words. What survives has exactly the shape POST /constraints
accepts, so the user confirms each one there, after any change.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.deps import CurrentUser, DbSession
from app.intake.timetable import check_timetable, sleep_window
from app.llm.base import LLMProvider, LLMProviderError, LLMValidationError
from app.llm.factory import get_llm_provider
from app.safety.crisis import check_text
from app.schemas.constraint import ConstraintCreate
from app.schemas.safety import SafetyResponse
from app.services import intake as intake_service
from app.services import timetable as service
from app.services.onboarding import count_recent_calls
from app.services.safety import safety_stop

router = APIRouter(prefix="/intake", tags=["intake"])

LLMDep = Annotated[LLMProvider, Depends(get_llm_provider)]


class TimetableProposalOut(BaseModel):
    """Either proposed commitments with notes, or a safety response. Nothing is saved."""

    constraints: list[ConstraintCreate] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    safety: SafetyResponse | None = None


@router.post("/timetable/propose", response_model=TimetableProposalOut)
def propose_timetable(user: CurrentUser, db: DbSession, provider: LLMDep) -> TimetableProposalOut:
    """Read the weekly timetable answer into fixed commitments the user can confirm."""
    answers = {row.question_key: row.value for row in intake_service.list_answers(db, user.id)}
    weekly = answers.get("weekly_fixed", "").strip()
    if not weekly:
        raise HTTPException(422, "Answer the question about what is fixed in your week first.")

    # 1. Safety first. The answer was checked when saved; this is the floor under that.
    check = check_text(weekly)
    if check.triggered:
        return TimetableProposalOut(safety=safety_stop(db, surface="intake", check=check))

    # 2. Ordinary limits.
    if count_recent_calls(db, user.id, purpose=service.PURPOSE) >= service.DAILY_LIMIT:
        raise HTTPException(429, "Daily timetable limit reached. Try tomorrow.")

    # 3. Only now does a model see the text. It sees this one answer and nothing else.
    try:
        proposal = service.ask_model(db, provider, user.id, weekly)
    except LLMValidationError:
        raise HTTPException(
            502, "The assistant could not read your timetable. Try again."
        ) from None
    except LLMProviderError:
        raise HTTPException(
            503, "The assistant is unavailable right now. Try again later."
        ) from None

    # 4. The code decides what survives.
    checked = check_timetable(proposal, weekly, sleep_window(answers))
    return TimetableProposalOut(
        constraints=[ConstraintCreate(**row) for row in checked.constraints],
        notes=list(checked.notes),
    )
