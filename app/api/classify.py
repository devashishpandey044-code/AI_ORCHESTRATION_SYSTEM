"""The one obstacle route that can reach a model.

Kept apart from app/api/intake.py on purpose: nothing in the intake routes can call a
model, and this route is the only place a stated problem is shown to one. Even here, the
scope floor runs first and the model is skipped whenever it fires.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.api.deps import CurrentUser, DbSession
from app.intake.classify import DecisionReason
from app.llm.base import LLMProvider, LLMProviderError, LLMValidationError
from app.llm.factory import get_llm_provider
from app.schemas.intake import ObstacleOut
from app.services import classify as service
from app.services.intake import get_obstacle

router = APIRouter(prefix="/obstacles", tags=["obstacles"])

LLMDep = Annotated[LLMProvider, Depends(get_llm_provider)]


class ClassificationOut(BaseModel):
    obstacle: ObstacleOut
    reason: DecisionReason
    model_called: bool


@router.post("/{obstacle_id}/classify", response_model=ClassificationOut)
def classify(
    obstacle_id: uuid.UUID, user: CurrentUser, db: DbSession, provider: LLMDep
) -> ClassificationOut:
    """Give a stated problem a roadblock type, or put it out of scope.

    The model only proposes. The code decides, and a model failure changes nothing.
    """
    obstacle = get_obstacle(db, user.id, obstacle_id)
    if obstacle is None:
        raise HTTPException(404, "Problem not found")
    try:
        decision = service.classify_obstacle(db, provider, obstacle)
    except service.ClassifyError as error:
        raise HTTPException(error.status_code, str(error)) from None
    except LLMValidationError:
        raise HTTPException(
            502, "The assistant could not produce a valid answer. Try again."
        ) from None
    except LLMProviderError:
        raise HTTPException(
            503, "The assistant is unavailable right now. Try again later."
        ) from None
    return ClassificationOut(
        obstacle=ObstacleOut.model_validate(obstacle),
        reason=decision.reason,
        model_called=decision.model_needed,
    )
