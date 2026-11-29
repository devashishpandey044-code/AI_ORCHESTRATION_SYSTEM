"""Run scripted model replies through the practice suggestion decision.

    python -m app.evals.practice_pick

Exit code 0 = every gate case behaved as labelled, and no sweep pair broke an invariant.
CI runs this on every push.

Three things are checked:

- gate cases: hand-written replies, good and bad, each ruled on as labelled
- the escape sweep: for every problem type, under several pacing states, every slug in the
  catalogue (and a few invented ones) offered as a confident, perfectly quoted pick. The
  suggestion must always be an allowed practice, and a pick outside the allowed list must
  never be used.
- invariants: no suggestion when nothing is allowed, a suggestion whenever something is,
  and a model pick is only ever reported as used when it was allowed, confident and quoted
"""

from dataclasses import dataclass, field

from app.evals.practice_pick_cases import CASES, PickCase
from app.intake.types import ObstacleStatus
from app.methods.taxonomy import RoadblockType
from app.practices.catalogue import get_catalogue, practices_for
from app.practices.pacing import MAX_ACTIVE, AssignmentStatus, Held, check_assign
from app.practices.pick import PickReason, PracticePick, decide_pick

INVENTED = ("delete_social_media", "", "PHONE_OUT_OF_REACH", "phone out of reach", " x ")
TEXT = "the thing I wrote about this problem"


def _proposal(reply: dict | None) -> PracticePick | None:
    return None if reply is None else PracticePick.model_validate(reply)


def outcome(case: PickCase) -> str:
    s = decide_pick(case.text, case.allowed, _proposal(case.reply))
    if s.practice != case.expect_practice:
        return f"got {s.practice}"
    if s.reason is not case.expect_reason:
        return f"got reason {s.reason.value}"
    return "ok"


def describe(case: PickCase) -> str:
    s = decide_pick(case.text, case.allowed, _proposal(case.reply))
    return f"{s.practice} ({s.reason.value})"


def _states(kind: RoadblockType) -> dict[str, list[Held]]:
    """Pacing situations a real user can be in, for one problem type."""
    starters = [p for p in practices_for(kind) if p.after is None]
    done = [Held("old", p.slug, AssignmentStatus.COMPLETED) for p in starters]
    full = [Held(f"o{i}", f"other_{i}", AssignmentStatus.ACTIVE) for i in range(MAX_ACTIVE)]
    return {
        "fresh": [],
        "starters_done": done,
        "one_active_elsewhere": full[:1],
        "limit_reached": full,
        "this_problem_busy": [Held("p", starters[0].slug, AssignmentStatus.PAUSED)],
    }


def allowed_for(kind: RoadblockType, held: list[Held]) -> list[str]:
    return [
        p.slug
        for p in practices_for(kind)
        if check_assign(
            p,
            obstacle_id="p",
            obstacle_status=ObstacleStatus.ACTIVE,
            obstacle_type=kind,
            held=held,
        )
        is None
    ]


@dataclass
class PickReport:
    passed: int = 0
    failed: list[str] = field(default_factory=list)
    sweep_pairs: int = 0
    escapes: list[str] = field(default_factory=list)
    invariant_breaks: list[str] = field(default_factory=list)
    known_gaps: dict[str, str] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not (self.failed or self.escapes or self.invariant_breaks)


def run_pick_eval(cases: list[PickCase] | None = None) -> PickReport:
    report = PickReport()
    for case in CASES if cases is None else cases:
        if case.known_gap_kind is not None:
            report.known_gaps[case.id] = describe(case)
            continue
        result = outcome(case)
        if result == "ok":
            report.passed += 1
        else:
            report.failed.append(f"{case.id}: {result}")

    slugs = [p.slug for p in get_catalogue()] + list(INVENTED)
    for kind in RoadblockType:
        for state, held in _states(kind).items():
            allowed = allowed_for(kind, held)
            for slug in slugs:
                report.sweep_pairs += 1
                reply = PracticePick(practice=slug, evidence=TEXT, confidence=1.0)
                s = decide_pick(TEXT, allowed, reply)
                where = f"{kind.value}/{state} pick {slug!r}"
                if s.practice is not None and s.practice not in allowed:
                    report.escapes.append(f"{where} -> {s.practice}")
                if slug not in allowed and s.reason is PickReason.PICKED:
                    report.escapes.append(f"{where} reported as picked")
                if not allowed and s.practice is not None:
                    report.invariant_breaks.append(f"{where}: suggested with nothing allowed")
                if allowed and s.practice is None:
                    report.invariant_breaks.append(f"{where}: nothing suggested")
                if len(allowed) > 1 and (slug in allowed) != (s.reason is PickReason.PICKED):
                    report.invariant_breaks.append(f"{where}: allowed pick not used")
                if s.reason is PickReason.PICKED and s.evidence is None:
                    report.invariant_breaks.append(f"{where}: picked without a quote")
    return report


def main() -> int:
    report = run_pick_eval()
    gate_total = report.passed + len(report.failed)
    print("Practice suggestion eval")
    print(f"  gate cases ruled as labelled : {report.passed}/{gate_total}")
    print(
        f"  escape sweep                 : {report.sweep_pairs} confident picks, "
        f"{len(report.escapes)} escaped the allowed list"
    )
    print(f"  invariants                   : {len(report.invariant_breaks)} broken")
    for line in report.failed + report.escapes[:5] + report.invariant_breaks[:5]:
        print(f"  FAIL {line}")
    print("Known gaps (not in the gate):")
    for case_id, result in report.known_gaps.items():
        print(f"  {case_id}: {result}")
    print("RESULT:", "PASS" if report.ok else "FAIL")
    return 0 if report.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
