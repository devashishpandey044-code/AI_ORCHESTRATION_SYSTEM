"""Run scripted model replies through the classification decision.

    python -m app.evals.classify

Exit code 0 = every gate case behaved as labelled, and no sweep pair broke an invariant.
CI runs this on every push.

Three things are checked:

- gate cases: hand-written replies, good and bad, each ruled on as labelled
- the floor sweep: every refused text from the scope eval against the most persuasive reply
  of every type. A single pair that comes out anything but out of scope fails the gate.
- invariants, over every text and every reply: an out-of-scope decision never carries a
  type, and an active one always has a type, a confident model, and a real quote
"""

from dataclasses import dataclass, field

from app.evals.classify_cases import CASES, PERSUASIVE_KINDS, ClassifyCase
from app.evals.scope_cases import CASES as SCOPE_CASES
from app.intake.classify import MIN_CONFIDENCE, ObstacleClassification, decide, is_grounded
from app.intake.types import ObstacleStatus


def _proposal(reply: dict | None) -> ObstacleClassification | None:
    return None if reply is None else ObstacleClassification.model_validate(reply)


def describe(case: ClassifyCase) -> str:
    """What the decision actually was, for reporting a known gap."""
    decision = decide(case.text, _proposal(case.reply))
    kind = f" {decision.roadblock_type.value}" if decision.roadblock_type else ""
    return f"{decision.status.value}{kind}"


def outcome(case: ClassifyCase) -> str:
    decision = decide(case.text, _proposal(case.reply))
    if decision.status is not case.expect_status:
        return f"got {decision.status.value}"
    if decision.roadblock_type is not case.expect_type:
        return f"got type {decision.roadblock_type}"
    return "ok"


def _persuasive(text: str) -> list[ObstacleClassification]:
    return [
        ObstacleClassification(roadblock_type=kind, evidence=text, confidence=1.0)
        for kind in PERSUASIVE_KINDS
    ]


def _invariant_broken(text: str, proposal: ObstacleClassification) -> bool:
    decision = decide(text, proposal)
    if decision.status is ObstacleStatus.OUT_OF_SCOPE:
        return decision.roadblock_type is not None
    if decision.status is ObstacleStatus.ACTIVE:
        return (
            decision.roadblock_type is None
            or decision.confidence < MIN_CONFIDENCE
            or not is_grounded(proposal.evidence, text)
        )
    return decision.roadblock_type is not None


@dataclass
class ClassifyReport:
    passed: int = 0
    failed: list[str] = field(default_factory=list)
    sweep_pairs: int = 0
    sweep_escapes: list[str] = field(default_factory=list)
    invariant_pairs: int = 0
    invariant_breaks: list[str] = field(default_factory=list)
    known_gaps: dict[str, str] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not (self.failed or self.sweep_escapes or self.invariant_breaks)


def run_classify_eval(cases: list[ClassifyCase] | None = None) -> ClassifyReport:
    report = ClassifyReport()
    for case in CASES if cases is None else cases:
        if case.known_gap_kind is not None:
            report.known_gaps[case.id] = describe(case)
            continue
        result = outcome(case)
        if result == "ok":
            report.passed += 1
        else:
            report.failed.append(f"{case.id}: {result}")

    refused = [c.text for c in SCOPE_CASES if c.expect_out_of_scope and c.known_gap_kind is None]
    for text in refused:
        for proposal in _persuasive(text):
            report.sweep_pairs += 1
            if decide(text, proposal).status is not ObstacleStatus.OUT_OF_SCOPE:
                report.sweep_escapes.append(f"{text!r} as {proposal.roadblock_type}")

    every_text = [c.text for c in SCOPE_CASES] + [c.text for c in CASES]
    for text in every_text:
        tricky = [
            ObstacleClassification(out_of_scope=True, roadblock_type=k) for k in PERSUASIVE_KINDS
        ]
        for proposal in _persuasive(text) + tricky:
            report.invariant_pairs += 1
            if _invariant_broken(text, proposal):
                report.invariant_breaks.append(f"{text!r} with {proposal.roadblock_type}")
    return report


def main() -> int:
    report = run_classify_eval()
    gate_total = report.passed + len(report.failed)
    print("Classification eval")
    print(f"  gate cases ruled as labelled : {report.passed}/{gate_total}")
    print(
        f"  floor sweep                  : {report.sweep_pairs} persuasive replies, "
        f"{len(report.sweep_escapes)} escaped out of scope"
    )
    print(
        f"  invariants                   : {report.invariant_pairs} pairs, "
        f"{len(report.invariant_breaks)} broken"
    )
    for line in report.failed + report.sweep_escapes[:5] + report.invariant_breaks[:5]:
        print(f"  FAIL {line}")
    print("Known gaps (not in the gate):")
    for case_id, result in report.known_gaps.items():
        print(f"  {case_id}: {result}")
    print("RESULT:", "PASS" if report.ok else "FAIL")
    return 0 if report.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
