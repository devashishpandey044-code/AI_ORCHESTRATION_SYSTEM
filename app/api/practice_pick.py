"""The one practice route that can reach a model.

Kept apart from app/api/practice_assignments.py on purpose: nothing there calls a model.
Here the model may suggest one practice, chosen only from the ones the pacing rules allow,
and nothing is saved. The user starts the practice with POST /assignments.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.api.deps import CurrentUser, DbSession
from app.llm.base import LLMProvider
from app.llm.factory import get_llm_provider
from app.practices.catalogue import get_practice
from app.practices.pacing import MESSAGES as REFUSALS
from app.practices.pick import MESSAGES, PickReason
from app.schemas.practice import PracticeOption, PracticeOut, practice_out
from app.services import practice_pick as service
from app.services.intake import get_obstacle

router = APIRouter(prefix="/obstacles", tags=["practices"])

LLMDep = Annotated[LLMProvider, Depends(get_llm_provider)]


class SuggestionOut(BaseModel):
    practice: PracticeOut | None
    reason: PickReason
    message: str
    evidence: str | None  # the user's own words, set only when the model's pick was used
    model_called: bool
    options: list[PracticeOption]


@router.post("/{obstacle_id}/practices/suggest", response_model=SuggestionOut)
def suggest_practice(
    obstacle_id: uuid.UUID, user: CurrentUser, db: DbSession, provider: LLMDep
) -> SuggestionOut:
    """Suggest one open practice for this problem. Nothing is saved."""
    obstacle = get_obstacle(db, user.id, obstacle_id)
    if obstacle is None:
        raise HTTPException(404, "Problem not found")
    suggestion, called, options = service.suggest(db, provider, user.id, obstacle)
    practice = get_practice(suggestion.practice) if suggestion.practice else None
    return SuggestionOut(
        practice=practice_out(practice) if practice else None,
        reason=suggestion.reason,
        message=MESSAGES[suggestion.reason],
        evidence=suggestion.evidence,
        model_called=called,
        options=[
            PracticeOption(
                practice=practice_out(p),
                allowed=refusal is None,
                reason=refusal,
                message=REFUSALS[refusal] if refusal is not None else None,
            )
            for p, refusal in options
        ],
    )
