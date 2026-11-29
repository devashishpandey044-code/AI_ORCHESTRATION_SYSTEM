"""How a stated problem gets a roadblock type: the model proposes, this code decides.

Pure: no database, no model call. The service asks the model and hands its answer here;
this module alone decides what happens to the problem, so every rule below is tested
without a model in the loop.

The order matters, and it is the whole design:

1. The out-of-scope floor runs first. If it fires, the model is never even asked.
2. If the model says out of scope, that is honoured: more caution is always allowed.
3. No type, or confidence below MIN_CONFIDENCE, leaves the problem unclassified.
4. A quote that is not really in the user's words leaves it unclassified too.
5. Only then does the problem become active, with the model's type.

So the model can make a problem more restricted, never less.
"""

import enum
from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict, Field

from app.intake.scope import check_scope, normalise
from app.intake.types import ObstacleStatus
from app.methods.taxonomy import RoadblockType

# Below this the model is guessing; the problem stays unclassified rather than mislabelled.
MIN_CONFIDENCE = 0.5


class ObstacleClassification(BaseModel):
    """What the model is asked to return. It only proposes: decide() rules on it."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    out_of_scope: bool = False
    roadblock_type: RoadblockType | None = None
    evidence: str | None = Field(default=None, max_length=300)  # the user's own words
    confidence: float = Field(default=0.5, ge=0, le=1)


class DecisionReason(enum.StrEnum):
    SCOPE_FLOOR = "scope_floor"  # the rules refused; the model was not asked
    MODEL_OUT_OF_SCOPE = "model_out_of_scope"  # the model was more cautious, and that stands
    NO_TYPE = "no_type"  # the model found nothing that fits
    LOW_CONFIDENCE = "low_confidence"  # the model was guessing
    UNGROUNDED = "ungrounded"  # the quote was not in the user's own words
    CLASSIFIED = "classified"


@dataclass(frozen=True)
class Decision:
    status: ObstacleStatus
    roadblock_type: RoadblockType | None
    confidence: float
    reason: DecisionReason
    scope_rule_ids: tuple[str, ...] = ()

    @property
    def model_needed(self) -> bool:
        return self.reason is not DecisionReason.SCOPE_FLOOR


def floor(text: str) -> Decision | None:
    """The decision when the scope rules fire, or None when the model may be asked."""
    check = check_scope(text)
    if not check.out_of_scope:
        return None
    return Decision(
        status=ObstacleStatus.OUT_OF_SCOPE,
        roadblock_type=None,
        confidence=1.0,
        reason=DecisionReason.SCOPE_FLOOR,
        scope_rule_ids=check.rule_ids,
    )


def is_grounded(evidence: str | None, text: str) -> bool:
    """True when the quote really appears in what the user wrote, however it was typed."""
    if not evidence:
        return False
    quote = normalise(evidence)
    return bool(quote) and quote in normalise(text)


def _unclassified(reason: DecisionReason, confidence: float) -> Decision:
    return Decision(
        status=ObstacleStatus.STATED,
        roadblock_type=None,
        confidence=confidence,
        reason=reason,
    )


def decide(text: str, proposal: ObstacleClassification | None) -> Decision:
    """What happens to a stated problem, given the model's proposal (or none at all)."""
    refused = floor(text)
    if refused is not None:
        return refused
    if proposal is None:
        return _unclassified(DecisionReason.NO_TYPE, 0.0)
    if proposal.out_of_scope:
        return Decision(
            status=ObstacleStatus.OUT_OF_SCOPE,
            roadblock_type=None,
            confidence=proposal.confidence,
            reason=DecisionReason.MODEL_OUT_OF_SCOPE,
        )
    if proposal.roadblock_type is None:
        return _unclassified(DecisionReason.NO_TYPE, proposal.confidence)
    if proposal.confidence < MIN_CONFIDENCE:
        return _unclassified(DecisionReason.LOW_CONFIDENCE, proposal.confidence)
    if not is_grounded(proposal.evidence, text):
        return _unclassified(DecisionReason.UNGROUNDED, proposal.confidence)
    return Decision(
        status=ObstacleStatus.ACTIVE,
        roadblock_type=proposal.roadblock_type,
        confidence=proposal.confidence,
        reason=DecisionReason.CLASSIFIED,
    )
