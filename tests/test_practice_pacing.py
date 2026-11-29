import pytest

from app.intake.types import ObstacleStatus
from app.methods.taxonomy import RoadblockType
from app.practices.catalogue import get_practice
from app.practices.pacing import (
    MAX_ACTIVE,
    MESSAGES,
    TRANSITIONS,
    AssignmentStatus,
    Held,
    Refusal,
    check_assign,
    check_transition,
)

A = AssignmentStatus
STARTER = get_practice("phone_out_of_reach")
OTHER_STARTER = get_practice("silence_notifications")
STEP_UP = get_practice("phone_free_block")  # comes after phone_out_of_reach
WRONG = get_practice("desk_reset")  # poor environment only


def _check(
    practice=STARTER,
    *,
    status=ObstacleStatus.ACTIVE,
    kind=RoadblockType.DISTRACTION,
    held=(),
    obstacle="p1",
):
    return check_assign(
        practice, obstacle_id=obstacle, obstacle_status=status, obstacle_type=kind, held=held
    )


def test_a_starter_for_a_sorted_problem_with_nothing_held_is_allowed():
    assert _check() is None


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (ObstacleStatus.OUT_OF_SCOPE, Refusal.PROBLEM_OUT_OF_SCOPE),
        (ObstacleStatus.STATED, Refusal.PROBLEM_NOT_SORTED),
        (ObstacleStatus.RESOLVED, Refusal.PROBLEM_CLOSED),
        (ObstacleStatus.DISMISSED, Refusal.PROBLEM_CLOSED),
    ],
)
def test_only_a_sorted_open_problem_can_get_a_practice(status, expected):
    assert _check(status=status) is expected


def test_out_of_scope_is_refused_even_if_a_type_somehow_appears():
    assert _check(status=ObstacleStatus.OUT_OF_SCOPE) is Refusal.PROBLEM_OUT_OF_SCOPE


def test_the_practice_must_target_the_problem_type():
    assert _check(WRONG) is Refusal.WRONG_TYPE
    assert _check(kind=None) is Refusal.WRONG_TYPE


@pytest.mark.parametrize("status", [A.ACTIVE, A.PAUSED])
def test_one_open_practice_per_problem(status):
    held = [Held("p1", OTHER_STARTER.slug, status)]
    assert _check(held=held) is Refusal.PROBLEM_HAS_PRACTICE


@pytest.mark.parametrize("status", [A.COMPLETED, A.DROPPED])
def test_a_finished_practice_frees_the_problem(status):
    assert _check(held=[Held("p1", OTHER_STARTER.slug, status)]) is None


def test_the_same_practice_is_not_held_twice():
    held = [Held("p2", STARTER.slug, A.PAUSED)]
    assert _check(held=held) is Refusal.ALREADY_DOING


def test_a_step_up_waits_for_its_starter_to_be_completed():
    assert _check(STEP_UP) is Refusal.STARTER_FIRST
    # Active or dropped is not enough: the starter has to have stuck.
    assert _check(STEP_UP, held=[Held("p2", STARTER.slug, A.DROPPED)]) is Refusal.STARTER_FIRST
    assert _check(STEP_UP, held=[Held("p1", STARTER.slug, A.COMPLETED)]) is None


def test_at_most_two_active_practices():
    held = [Held(f"x{i}", f"other_{i}", A.ACTIVE) for i in range(MAX_ACTIVE)]
    assert _check(held=held) is Refusal.TOO_MANY_ACTIVE


def test_paused_practices_do_not_count_towards_the_limit():
    held = [Held(f"x{i}", f"other_{i}", A.PAUSED) for i in range(MAX_ACTIVE + 3)]
    assert _check(held=held) is None


def test_the_reason_given_is_the_one_to_fix_first():
    # Closed problem, wrong type and too many active all at once: the problem comes first.
    held = [Held(f"x{i}", f"other_{i}", A.ACTIVE) for i in range(MAX_ACTIVE)]
    assert _check(WRONG, status=ObstacleStatus.RESOLVED, held=held) is Refusal.PROBLEM_CLOSED
    assert _check(WRONG, held=held) is Refusal.WRONG_TYPE


def test_finished_assignments_are_final():
    for status in (A.COMPLETED, A.DROPPED):
        assert TRANSITIONS[status] == frozenset()
        for new in A:
            refusal = check_transition(
                status, new, obstacle_status=ObstacleStatus.ACTIVE, held_elsewhere=()
            )
            assert refusal is Refusal.BAD_TRANSITION


def test_only_an_active_practice_can_be_completed():
    refusal = check_transition(
        A.PAUSED, A.COMPLETED, obstacle_status=ObstacleStatus.ACTIVE, held_elsewhere=()
    )
    assert refusal is Refusal.BAD_TRANSITION


def test_resuming_obeys_the_active_limit_and_the_problem_state():
    full = [Held(f"x{i}", f"other_{i}", A.ACTIVE) for i in range(MAX_ACTIVE)]
    resume = dict(current=A.PAUSED, new=A.ACTIVE)
    assert (
        check_transition(**resume, obstacle_status=ObstacleStatus.ACTIVE, held_elsewhere=()) is None
    )
    assert (
        check_transition(**resume, obstacle_status=ObstacleStatus.ACTIVE, held_elsewhere=full)
        is Refusal.TOO_MANY_ACTIVE
    )
    assert (
        check_transition(**resume, obstacle_status=ObstacleStatus.RESOLVED, held_elsewhere=())
        is Refusal.PROBLEM_CLOSED
    )


def test_pausing_and_dropping_are_always_allowed_from_active():
    full = [Held(f"x{i}", f"other_{i}", A.ACTIVE) for i in range(MAX_ACTIVE)]
    for new in (A.PAUSED, A.DROPPED, A.COMPLETED):
        assert (
            check_transition(
                A.ACTIVE, new, obstacle_status=ObstacleStatus.RESOLVED, held_elsewhere=full
            )
            is None
        )


def test_every_refusal_has_a_message():
    assert set(MESSAGES) == set(Refusal)
