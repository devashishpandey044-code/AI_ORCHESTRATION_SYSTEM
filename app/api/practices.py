"""Read-only routes for the practice catalogue.

Unauthenticated on purpose, like the intake questions: the catalogue is fixed content with
no user data in it. Each practice comes back with the evidence, warnings and escalation
note of the method that backs it, so nothing about a practice has to be taken on trust.
"""

from fastapi import APIRouter, HTTPException

from app.methods.taxonomy import RoadblockType
from app.practices.catalogue import get_catalogue, get_practice
from app.practices.model import Level
from app.schemas.practice import PracticeOut, practice_out

router = APIRouter(prefix="/practices", tags=["practices"])


@router.get("", response_model=list[PracticeOut])
def list_practices(
    roadblock: RoadblockType | None = None, level: Level | None = None
) -> list[PracticeOut]:
    """The whole catalogue, or the practices for one kind of problem."""
    return [
        practice_out(p)
        for p in get_catalogue()
        if (roadblock is None or roadblock in p.targets) and (level is None or p.level is level)
    ]


@router.get("/{slug}", response_model=PracticeOut)
def read_practice(slug: str) -> PracticeOut:
    practice = get_practice(slug)
    if practice is None:
        raise HTTPException(404, "Practice not found")
    return practice_out(practice)
