"""Which practice to suggest for a problem: the model proposes, this code decides.

Pure: no database, no model call. The service works out which practices the pacing rules
allow, asks the model to pick one, and hands its answer here. This module alone decides
what is suggested, so the model can only ever choose from what the rules already allow.

The order:

1. No allowed practice: nothing is suggested, and the model is never asked.
2. Exactly one allowed practice: that is the suggestion. There is nothing to choose.
3. The model's pick must be one of the allowed slugs, exactly. Anything else, including a
   real practice the rules refused or one it made up, is thrown away.
4. A low-confidence pick or a quote that is not in the user's words is thrown away too.
5. Whenever a pick is thrown away, the suggestion falls back to the first allowed practice
   in catalogue order, so the user always gets a safe suggestion and is told why.

Nothing here saves anything: the user still confirms the suggestion with POST /assignments.
"""

import enum
from collections.abc import Sequence
from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict, Field

from app.intake.classify import is_grounded

# Below this the model is guessing; the safe default is suggested instead.
MIN_CONFIDENCE = 0.5


class PracticePick(BaseModel):
    """What the model is asked to return. It only proposes: decide_pick() rules on it."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    practice: str | None = Field(default=None, max_length=60)  # a slug from the options
    evidence: str | None = Field(default=None, max_length=300)  # the user's own words
    confidence: float = Field(default=0.5, ge=0, le=1)


class PickReason(enum.StrEnum):
    NO_OPTIONS = "no_options"  # the pacing rules allow nothing now; the model was not asked
    ONLY_ONE = "only_one"  # one practice allowed, so there was nothing to choose
    PICKED = "picked"  # the model's pick passed every check
    NO_PICK = "no_pick"  # the model picked nothing, so the default was used
    NOT_AN_OPTION = "not_an_option"  # the pick was not one of the allowed practices
    LOW_CONFIDENCE = "low_confidence"  # the model was guessing
    UNGROUNDED = "ungrounded"  # the quote was not in the user's words
    MODEL_UNAVAILABLE = "model_unavailable"  # the call failed, so the default was used
    LIMIT_REACHED = "limit_reached"  # the daily model limit is used up, so the default was used


MESSAGES: dict[PickReason, str] = {
    PickReason.NO_OPTIONS: (
        "No practice can start for this problem right now. Each option says why."
    ),
    PickReason.ONLY_ONE: "Only one practice fits right now, so that is the suggestion.",
    PickReason.PICKED: "Suggested because of what you wrote.",
    PickReason.NO_PICK: "The assistant did not pick one, so the first open practice is suggested.",
    PickReason.NOT_AN_OPTION: (
        "The assistant picked a practice that is not open to you right now, so its pick was "
        "thrown away and the first open practice is suggested instead."
    ),
    PickReason.LOW_CONFIDENCE: (
        "The assistant was not sure, so the first open practice is suggested."
    ),
    PickReason.UNGROUNDED: (
        "The assistant's reason did not quote your words, so its pick was thrown away and the "
        "first open practice is suggested instead."
    ),
    PickReason.MODEL_UNAVAILABLE: (
        "The assistant is unavailable right now, so the first open practice is suggested."
    ),
    PickReason.LIMIT_REACHED: (
        "Today's suggestion limit is used up, so the first open practice is suggested."
    ),
}


@dataclass(frozen=True)
class Suggestion:
    practice: str | None  # always one of the allowed slugs, or None when none are allowed
    reason: PickReason
    evidence: str | None = None  # set only when the model's pick was accepted
    confidence: float = 0.0


def before_model(allowed: Sequence[str]) -> Suggestion | None:
    """The suggestion when there is nothing to choose, or None when the model may be asked."""
    if not allowed:
        return Suggestion(practice=None, reason=PickReason.NO_OPTIONS)
    if len(allowed) == 1:
        return Suggestion(practice=allowed[0], reason=PickReason.ONLY_ONE, confidence=1.0)
    return None


def fallback(allowed: Sequence[str], reason: PickReason, confidence: float = 0.0) -> Suggestion:
    return Suggestion(practice=allowed[0], reason=reason, confidence=confidence)


def decide_pick(text: str, allowed: Sequence[str], proposal: PracticePick | None) -> Suggestion:
    """What to suggest for a problem, given the allowed slugs and the model's proposal."""
    early = before_model(allowed)
    if early is not None:
        return early
    if proposal is None or not proposal.practice:
        return fallback(allowed, PickReason.NO_PICK)
    # Exact match only: no case folding or fuzzy matching that could turn a near miss into
    # a practice the rules never offered.
    if proposal.practice not in allowed:
        return fallback(allowed, PickReason.NOT_AN_OPTION, proposal.confidence)
    if proposal.confidence < MIN_CONFIDENCE:
        return fallback(allowed, PickReason.LOW_CONFIDENCE, proposal.confidence)
    if not is_grounded(proposal.evidence, text):
        return fallback(allowed, PickReason.UNGROUNDED, proposal.confidence)
    return Suggestion(
        practice=proposal.practice,
        reason=PickReason.PICKED,
        evidence=proposal.evidence,
        confidence=proposal.confidence,
    )
