"""Which practice a user may take on, and when. Pure rules: no database, no model.

The point of pacing is that a person changes one or two habits at a time, not ten. So:
at most two practices are active at once, a problem gets one practice at a time, a
step-up waits until its starter has stuck, and a problem the app does not advise on
never gets a practice at all.

The service layer turns database rows into Held values and asks these functions; the
same rules then hold for every route that assigns or resumes a practice.
"""

import enum
from collections.abc import Hashable, Sequence
from dataclasses import dataclass

from app.intake.types import ObstacleStatus
from app.methods.taxonomy import RoadblockType
from app.practices.model import Level, Practice

MAX_ACTIVE = 2


class AssignmentStatus(enum.StrEnum):
    ACTIVE = "active"  # in the plan every day it is due
    PAUSED = "paused"  # kept, but out of the plan until resumed
    COMPLETED = "completed"  # it stuck; its step-up becomes available
    DROPPED = "dropped"  # stopped without sticking


# Still held by the user: one of these per problem, and paused ones can come back.
OPEN_STATUSES: frozenset[AssignmentStatus] = frozenset(
    {AssignmentStatus.ACTIVE, AssignmentStatus.PAUSED}
)

# Where each status may go next. Completed and dropped are final: starting again is a
# new assignment, so the history of what was tried stays true.
TRANSITIONS: dict[AssignmentStatus, frozenset[AssignmentStatus]] = {
    AssignmentStatus.ACTIVE: frozenset(
        {AssignmentStatus.PAUSED, AssignmentStatus.COMPLETED, AssignmentStatus.DROPPED}
    ),
    AssignmentStatus.PAUSED: frozenset({AssignmentStatus.ACTIVE, AssignmentStatus.DROPPED}),
    AssignmentStatus.COMPLETED: frozenset(),
    AssignmentStatus.DROPPED: frozenset(),
}


class Refusal(enum.StrEnum):
    PROBLEM_OUT_OF_SCOPE = "problem_out_of_scope"
    PROBLEM_NOT_SORTED = "problem_not_sorted"
    PROBLEM_CLOSED = "problem_closed"
    WRONG_TYPE = "wrong_type"
    PROBLEM_HAS_PRACTICE = "problem_has_practice"
    ALREADY_DOING = "already_doing"
    STARTER_FIRST = "starter_first"
    TOO_MANY_ACTIVE = "too_many_active"
    BAD_TRANSITION = "bad_transition"


MESSAGES: dict[Refusal, str] = {
    Refusal.PROBLEM_OUT_OF_SCOPE: (
        "This problem is outside what the app advises on, so it never gets a practice."
    ),
    Refusal.PROBLEM_NOT_SORTED: "Sort this problem first, so the practice can fit its type.",
    Refusal.PROBLEM_CLOSED: "This problem is resolved or dismissed. Reopen it to add a practice.",
    Refusal.WRONG_TYPE: "This practice is not meant for this kind of problem.",
    Refusal.PROBLEM_HAS_PRACTICE: (
        "This problem already has a practice. Finish or drop it first: one practice "
        "per problem keeps it clear what is working."
    ),
    Refusal.ALREADY_DOING: "You are already doing this practice for another problem.",
    Refusal.STARTER_FIRST: (
        "This is a step-up. Complete its starter practice first, so it builds on a habit "
        "that has already stuck."
    ),
    Refusal.TOO_MANY_ACTIVE: (
        f"You already have {MAX_ACTIVE} active practices. Pause or finish one first: "
        "changing more than two habits at once rarely lasts."
    ),
    Refusal.BAD_TRANSITION: "A practice cannot move to that status from where it is now.",
}


@dataclass(frozen=True, slots=True)
class Held:
    """One practice the user has taken on, open or finished."""

    obstacle_id: Hashable
    practice: str
    status: AssignmentStatus


def _problem_refusal(status: ObstacleStatus) -> Refusal | None:
    if status is ObstacleStatus.OUT_OF_SCOPE:
        return Refusal.PROBLEM_OUT_OF_SCOPE
    if status is ObstacleStatus.STATED:
        return Refusal.PROBLEM_NOT_SORTED
    if status is not ObstacleStatus.ACTIVE:
        return Refusal.PROBLEM_CLOSED
    return None


def _active_count(held: Sequence[Held]) -> int:
    return sum(1 for h in held if h.status is AssignmentStatus.ACTIVE)


def check_assign(
    practice: Practice,
    *,
    obstacle_id: Hashable,
    obstacle_status: ObstacleStatus,
    obstacle_type: RoadblockType | None,
    held: Sequence[Held],
) -> Refusal | None:
    """Why this practice cannot start now for this problem, or None if it can.

    Checks run from the problem outwards, so the reason given is the one to fix first.
    """
    refusal = _problem_refusal(obstacle_status)
    if refusal is not None:
        return refusal
    if obstacle_type is None or obstacle_type not in practice.targets:
        return Refusal.WRONG_TYPE
    if any(h.obstacle_id == obstacle_id and h.status in OPEN_STATUSES for h in held):
        return Refusal.PROBLEM_HAS_PRACTICE
    if any(h.practice == practice.slug and h.status in OPEN_STATUSES for h in held):
        return Refusal.ALREADY_DOING
    if practice.level is Level.STEP_UP and not any(
        h.practice == practice.after and h.status is AssignmentStatus.COMPLETED for h in held
    ):
        return Refusal.STARTER_FIRST
    if _active_count(held) >= MAX_ACTIVE:
        return Refusal.TOO_MANY_ACTIVE
    return None


def check_transition(
    current: AssignmentStatus,
    new: AssignmentStatus,
    *,
    obstacle_status: ObstacleStatus,
    held_elsewhere: Sequence[Held],
) -> Refusal | None:
    """Why this assignment cannot move from current to new, or None if it can.

    held_elsewhere is everything the user holds except this assignment.
    """
    if new not in TRANSITIONS[current]:
        return Refusal.BAD_TRANSITION
    if new is AssignmentStatus.ACTIVE:
        # Resuming is starting again as far as the limits are concerned.
        refusal = _problem_refusal(obstacle_status)
        if refusal is not None:
            return refusal
        if _active_count(held_elsewhere) >= MAX_ACTIVE:
            return Refusal.TOO_MANY_ACTIVE
    return None
