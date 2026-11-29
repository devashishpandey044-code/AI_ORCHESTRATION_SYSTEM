"""Run scripted timetable readings through the checking layer.

    python -m app.evals.timetable

Exit code 0 = every gate case was ruled on as labelled, and no sweep or invariant broke.
CI runs this on every push.

- gate cases: hand-written replies, good and bad, each ruled on as labelled
- the hallucinated-time sweep: every correctly kept commitment, with its start moved to every
  hour of the day. A moved start that no number in the quote could mean must be dropped.
- invariants over everything kept: its quote is real, both times are in that quote, and it
  starts before it ends
"""

from dataclasses import dataclass, field

from app.evals.timetable_cases import CASES, TimetableCase
from app.intake.timetable import (
    TimetableProposal,
    check_timetable,
    is_grounded,
    mentioned_times,
)


def _verdicts(case: TimetableCase) -> dict[str, str]:
    proposal = TimetableProposal.model_validate({"commitments": case.reply})
    checked = check_timetable(proposal, case.text, case.sleep)
    out = {}
    for verdict in checked.verdicts:
        if verdict.kept and verdict.flags:
            out[verdict.title] = "kept:" + ",".join(sorted(verdict.flags))
        else:
            out[verdict.title] = verdict.reason
    return out


def _hhmm(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


@dataclass
class TimetableReport:
    passed: int = 0
    failed: list[str] = field(default_factory=list)
    sweep_shifts: int = 0
    sweep_escapes: list[str] = field(default_factory=list)
    kept_checked: int = 0
    invariant_breaks: list[str] = field(default_factory=list)
    known_gaps: dict[str, str] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not (self.failed or self.sweep_escapes or self.invariant_breaks)


def run_timetable_eval(cases: list[TimetableCase] | None = None) -> TimetableReport:
    report = TimetableReport()
    chosen = CASES if cases is None else cases
    for case in chosen:
        got = _verdicts(case)
        if case.known_gap_kind is not None:
            report.known_gaps[case.id] = "; ".join(f"{k}={v}" for k, v in sorted(got.items()))
        elif got == case.expect:
            report.passed += 1
        else:
            report.failed.append(f"{case.id}: expected {case.expect}, got {got}")

    for case in chosen:
        if case.known_gap_kind is not None:
            continue
        for item in case.reply:
            if case.expect.get(item["title"], "").split(":")[0] != "kept":
                continue
            allowed = mentioned_times(item["evidence"])
            end = int(item["end_time"][:2]) * 60 + int(item["end_time"][3:])
            for hour in range(24):
                start = hour * 60
                if start in allowed or start >= end:
                    continue
                report.sweep_shifts += 1
                moved = case.reply.copy()
                moved = [dict(i, start_time=_hhmm(start)) if i is item else i for i in moved]
                shifted = TimetableCase(case.id, case.text, moved, {}, case.sleep)
                if _verdicts(shifted).get(item["title"]) != "time_not_in_words":
                    report.sweep_escapes.append(f"{case.id}: start {_hhmm(start)} was kept")

    for case in chosen:
        proposal = TimetableProposal.model_validate({"commitments": case.reply})
        checked = check_timetable(proposal, case.text, case.sleep)
        by_title = {item.title: item for item in proposal.commitments}
        for row in checked.constraints:
            report.kept_checked += 1
            item = by_title[row["title"]]
            times = mentioned_times(item.evidence)
            start = row["start_time"].hour * 60 + row["start_time"].minute
            end = row["end_time"].hour * 60 + row["end_time"].minute
            if not is_grounded(item.evidence, case.text):
                report.invariant_breaks.append(f"{case.id}: kept an ungrounded quote")
            if start not in times or end not in times:
                report.invariant_breaks.append(f"{case.id}: kept a time not in the quote")
            if start >= end:
                report.invariant_breaks.append(
                    f"{case.id}: kept a window that does not start first"
                )
    return report


def main() -> int:
    report = run_timetable_eval()
    total = report.passed + len(report.failed)
    print("Timetable eval")
    print(f"  gate cases ruled as labelled : {report.passed}/{total}")
    print(
        f"  hallucinated-time sweep      : {report.sweep_shifts} moved starts, "
        f"{len(report.sweep_escapes)} kept"
    )
    print(
        f"  invariants                   : {report.kept_checked} kept commitments, "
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
