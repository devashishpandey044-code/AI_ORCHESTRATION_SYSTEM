"""Shapes for the practice catalogue and the practices a user has taken on."""

import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field

from app.methods.loader import get_method
from app.methods.schema import EvidenceLevel
from app.methods.taxonomy import RoadblockType
from app.practices.model import Cadence, Level, Practice, Slot
from app.practices.pacing import AssignmentStatus, Refusal


class PracticeOut(BaseModel):
    """One practice, with the evidence and warnings of the method that backs it."""

    slug: str
    title: str
    action: str
    done_when: str
    minutes: int
    targets: list[RoadblockType]
    slot: Slot
    cadence: Cadence
    level: Level
    after: str | None
    counts_as_focus: bool
    method: str
    method_title: str
    evidence_level: EvidenceLevel
    contraindications: list[str]
    escalation_note: str | None


def practice_out(practice: Practice) -> PracticeOut:
    method = get_method(practice.method)
    # get_catalogue() has already checked every practice's method exists.
    if method is None:
        raise RuntimeError(f"{practice.slug}: method {practice.method} is missing")
    return PracticeOut(
        slug=practice.slug,
        title=practice.title,
        action=practice.action,
        done_when=practice.done_when,
        minutes=practice.minutes,
        targets=list(practice.targets),
        slot=practice.slot,
        cadence=practice.cadence,
        level=practice.level,
        after=practice.after,
        counts_as_focus=practice.counts_as_focus,
        method=method.slug,
        method_title=method.title,
        evidence_level=method.evidence_level,
        contraindications=list(method.contraindications),
        escalation_note=method.escalation_note,
    )


class PracticeOption(BaseModel):
    """A practice that fits a problem, and whether it can start now."""

    practice: PracticeOut
    allowed: bool
    reason: Refusal | None = None
    message: str | None = None


class AssignIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    obstacle_id: uuid.UUID
    practice_slug: str = Field(min_length=3, max_length=60)


class AssignmentUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: AssignmentStatus


class AssignmentRecord(BaseModel):
    """An assignment as stored. Used by the data export."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    obstacle_id: uuid.UUID
    practice_slug: str
    status: AssignmentStatus
    started_on: date
    ended_on: date | None
    created_at: datetime


class AssignmentOut(AssignmentRecord):
    # None only if the practice has since left the catalogue; the row is kept as history.
    practice: PracticeOut | None = None
