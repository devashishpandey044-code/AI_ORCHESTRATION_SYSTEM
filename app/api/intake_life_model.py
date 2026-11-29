"""Propose a Life Model from the written intake answers. Nothing is saved here.

This reuses the onboarding extraction rather than building a second one: the same prompt,
the same model call, the same quote check. The user confirms through the existing
POST /onboarding/confirm, so there is still exactly one way a Life Model gets saved.

The one addition: the model is shown each question with its answer, so the quote check
runs a second time against the answers alone. A quote that matched only the question
wording is downgraded to a guess, with a note.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import CurrentUser, DbSession
from app.core.config import get_settings
from app.intake.compose import MAX_CHARS, compose
from app.llm.base import LLMProvider, LLMProviderError, LLMValidationError
from app.llm.factory import get_llm_provider
from app.safety.crisis import check_text
from app.schemas.onboarding import OnboardingProposal
from app.services import intake as intake_service
from app.services.onboarding import count_recent_calls, propose_life_model, verify_proposal
from app.services.safety import safety_stop

router = APIRouter(prefix="/intake", tags=["intake"])

LLMDep = Annotated[LLMProvider, Depends(get_llm_provider)]


@router.post("/life-model/propose", response_model=OnboardingProposal)
def propose_from_intake(user: CurrentUser, db: DbSession, provider: LLMDep) -> OnboardingProposal:
    """Turn the written intake answers into a proposed Life Model, for the user to confirm."""
    answers = {row.question_key: row.value for row in intake_service.list_answers(db, user.id)}
    composed = compose(answers)
    if not composed.keys:
        raise HTTPException(422, "Answer at least one of the written questions first.")

    # 1. Safety first. Each answer was checked when saved; this is the floor under that.
    check = check_text(composed.own_words)
    if check.triggered:
        return OnboardingProposal(safety=safety_stop(db, surface="intake", check=check))

    # 2. Ordinary limits.
    if len(composed.for_model) > MAX_CHARS:
        raise HTTPException(
            422, "Your written answers are too long to read in one go. Shorten one or two."
        )
    if count_recent_calls(db, user.id) >= get_settings().onboarding_daily_limit:
        raise HTTPException(429, "Daily onboarding limit reached. Try tomorrow.")

    # 3. Only now does a model see the text.
    try:
        data, notes = propose_life_model(db, provider, user.id, composed.for_model)
    except LLMValidationError:
        raise HTTPException(
            502, "The assistant could not produce a valid proposal. Try again."
        ) from None
    except LLMProviderError:
        raise HTTPException(
            503, "The assistant is unavailable right now. Try again later."
        ) from None

    # 4. The model saw the questions too. A quote must come from the answers alone.
    data, stricter = verify_proposal(data, composed.own_words)
    return OnboardingProposal(proposal=data, notes=list(dict.fromkeys([*notes, *stricter])))
