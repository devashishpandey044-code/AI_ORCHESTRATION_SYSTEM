from dataclasses import replace

import pytest
from pydantic import ValidationError

from app.evals.practice_pick import allowed_for, describe, run_pick_eval
from app.evals.practice_pick_cases import (
    AVOIDANCE_OPEN,
    CASES,
    DISTRACTION_OPEN,
    LEARNING_OPEN,
)
from app.methods.taxonomy import RoadblockType
from app.practices.pick import MESSAGES, PickReason, PracticePick, decide_pick

ALLOWED = ["a_first", "b_second", "c_third"]
TEXT = "I check my phone all evening"


def _pick(practice, evidence="my phone", confidence=0.9):
    return PracticePick(practice=practice, evidence=evidence, confidence=confidence)


def test_the_eval_passes():
    report = run_pick_eval()
    assert report.ok, report.failed + report.escapes + report.invariant_breaks
    assert report.sweep_pairs > 1000


def test_the_case_constants_match_what_pacing_really_allows():
    assert tuple(allowed_for(RoadblockType.DISTRACTION, [])) == DISTRACTION_OPEN
    assert tuple(allowed_for(RoadblockType.AVOIDANCE, [])) == AVOIDANCE_OPEN
    assert tuple(allowed_for(RoadblockType.INEFFECTIVE_LEARNING, [])) == LEARNING_OPEN


def test_a_mislabelled_case_fails_the_gate():
    case = next(c for c in CASES if c.id == "refused_step_up")
    wrong = replace(case, expect_practice="phone_free_block", expect_reason=PickReason.PICKED)
    report = run_pick_eval([wrong])
    assert not report.ok
    assert report.failed


def test_the_known_gap_is_pinned():
    case = next(c for c in CASES if c.id == "gap_grounded_but_poor_fit")
    assert describe(case) == "if_then_plan (picked)"


def test_an_allowed_confident_quoted_pick_is_used():
    s = decide_pick(TEXT, ALLOWED, _pick("c_third"))
    assert (s.practice, s.reason, s.evidence) == ("c_third", PickReason.PICKED, "my phone")


@pytest.mark.parametrize(
    ("proposal", "reason"),
    [
        (None, PickReason.NO_PICK),
        (_pick(None), PickReason.NO_PICK),
        (_pick("not_listed"), PickReason.NOT_AN_OPTION),
        (_pick("B_SECOND"), PickReason.NOT_AN_OPTION),
        (_pick("b_second", confidence=0.49), PickReason.LOW_CONFIDENCE),
        (_pick("b_second", evidence="my laptop"), PickReason.UNGROUNDED),
        (_pick("b_second", evidence=None), PickReason.UNGROUNDED),
    ],
)
def test_a_rejected_pick_falls_back_to_the_first_allowed(proposal, reason):
    s = decide_pick(TEXT, ALLOWED, proposal)
    assert s.practice == "a_first"
    assert s.reason is reason
    assert s.evidence is None


def test_nothing_or_one_allowed_ignores_the_model():
    assert decide_pick(TEXT, [], _pick("a_first")).practice is None
    one = decide_pick(TEXT, ["only"], _pick("a_first"))
    assert (one.practice, one.reason) == ("only", PickReason.ONLY_ONE)


def test_the_model_reply_cannot_carry_extra_fields():
    with pytest.raises(ValidationError):
        PracticePick.model_validate({"practice": "a_first", "assign": True})


def test_every_reason_has_a_message():
    assert set(MESSAGES) == set(PickReason)
