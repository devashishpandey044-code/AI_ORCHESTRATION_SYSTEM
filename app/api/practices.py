"""Read-only routes for the practice catalogue.

Unauthenticated on purpose, like the intake questions: the catalogue is fixed content with
no user data in it. Each practice comes back with the evidence, warnings and escalation
note of the method that backs it, so nothing about a practice has to be taken on trust.
"""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.methods.loader import get_method
from app.methods.schema import EvidenceLevel
from app.methods.taxonomy import RoadblockType
from app.practices.catalogue import get_catalogue, get_practice
from app.practices.model import Cadence, Level, Practice, Slot

router = APIRouter(prefix="/practices", tags=["practices"])


class PracticeOut(BaseModel):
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


def to_out(practice: Practice) -> PracticeOut:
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


@router.get("", response_model=list[PracticeOut])
def list_practices(
    roadblock: RoadblockType | None = None, level: Level | None = None
) -> list[PracticeOut]:
    """The whole catalogue, or the practices for one kind of problem."""
    return [
        to_out(p)
        for p in get_catalogue()
        if (roadblock is None or roadblock in p.targets) and (level is None or p.level is level)
    ]


@router.get("/{slug}", response_model=PracticeOut)
def read_practice(slug: str) -> PracticeOut:
    practice = get_practice(slug)
    if practice is None:
        raise HTTPException(404, "Practice not found")
    return to_out(practice)
