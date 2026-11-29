from dataclasses import replace

import pytest

from app.methods.loader import get_library
from app.methods.taxonomy import SENSITIVE, RoadblockType
from app.practices.catalogue import PRACTICES, get_catalogue, get_practice, practices_for
from app.practices.model import Level, validate

LIBRARY = get_library()


def _find(slug):
    return next(p for p in PRACTICES if p.slug == slug)


def _swap(which, **changes):
    """The real catalogue with one practice changed."""
    return [replace(p, **changes) if p.slug == which else p for p in PRACTICES]


def test_the_real_catalogue_follows_every_rule():
    assert validate(PRACTICES, LIBRARY) == []
    assert get_catalogue() == PRACTICES


def test_every_method_in_the_library_backs_at_least_one_practice():
    used = {p.method for p in PRACTICES}
    assert {m.slug for m in LIBRARY} <= used


def test_every_problem_type_with_a_method_has_a_starter():
    for kind in {t for m in LIBRARY for t in m.targets}:
        assert practices_for(kind, Level.STARTER), kind


def test_a_step_up_is_offered_for_the_same_problem_as_its_starter():
    for p in PRACTICES:
        if p.level is Level.STEP_UP:
            first = _find(p.after)
            assert set(first.targets) & set(p.targets)


def test_sensitive_practices_are_short_and_never_focus_work():
    for p in PRACTICES:
        if SENSITIVE & set(p.targets):
            assert not p.counts_as_focus
            assert p.minutes <= 15


def test_lookup_helpers():
    assert get_practice("two_minute_start").method == "implementation_intentions"
    assert get_practice("no_such_practice") is None
    starters = practices_for(RoadblockType.DISTRACTION, Level.STARTER)
    assert starters and all(p.level is Level.STARTER for p in starters)


# Each rule, broken one at a time. Every case must produce the problem it is named for.
BROKEN = [
    ("bad slug", _swap("hard_stop", slug="Hard-Stop"), "slug must be lowercase"),
    ("short title", _swap("hard_stop", title="Hi"), "title must be 3 to 60"),
    ("long action", _swap("hard_stop", action="x" * 241), "action must be 20 to 240"),
    ("padded text", _swap("hard_stop", done_when=" Stopped at the time. "), "leading or trailing"),
    ("zero minutes", _swap("hard_stop", minutes=0), "minutes must be 1 to 30"),
    ("long practice", _swap("pick_three", minutes=31), "minutes must be 1 to 30"),
    ("no targets", _swap("pick_three", targets=()), "needs at least one target"),
    (
        "repeated target",
        _swap("pick_three", targets=(RoadblockType.OVERLOAD, RoadblockType.OVERLOAD)),
        "targets must not repeat",
    ),
    ("unknown method", _swap("pick_three", method="mind_palace"), "not in the method library"),
    (
        "target the method does not cover",
        _swap("desk_reset", targets=(RoadblockType.POOR_ENVIRONMENT, RoadblockType.AVOIDANCE)),
        "does not target avoidance",
    ),
    (
        "sensitive practice adds focus",
        _swap("hard_stop", counts_as_focus=True),
        "cannot add focus work",
    ),
    ("sensitive practice too long", _swap("real_break", minutes=20), "at most 15 minutes"),
    ("starter with an after", _swap("pick_three", after="hard_stop"), "starter practice cannot"),
    ("step-up without an after", _swap("drop_one", after=None), "must name the starter"),
    ("after a missing practice", _swap("drop_one", after="gone"), "not in the catalogue"),
    ("after a step-up", _swap("drop_one", after="plan_to_eighty"), "which is not a starter"),
    (
        "after an unrelated starter",
        _swap("drop_one", after="desk_reset"),
        "shares no target with desk_reset",
    ),
    ("duplicate slug", [*PRACTICES, PRACTICES[0]], "duplicate slug"),
]


@pytest.mark.parametrize(("name", "practices", "expected"), BROKEN, ids=[b[0] for b in BROKEN])
def test_each_rule_catches_what_it_is_for(name, practices, expected):
    problems = validate(practices, LIBRARY)
    assert problems, name
    assert any(expected in problem for problem in problems), problems


def test_a_sensitive_practice_needs_a_method_with_an_escalation_note():
    library = [
        m.model_copy(update={"escalation_note": None}) if m.slug == "consistent_wake_time" else m
        for m in LIBRARY
    ]
    problems = validate(PRACTICES, library)
    assert any("has no escalation note" in p for p in problems)


def test_a_problem_type_left_without_a_starter_is_reported():
    without = [p for p in PRACTICES if RoadblockType.POOR_ENVIRONMENT not in p.targets]
    problems = validate(without, LIBRARY)
    assert "no starter practice for poor_environment" in problems
