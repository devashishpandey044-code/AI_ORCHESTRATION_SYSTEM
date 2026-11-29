"""Logging practices day by day, and reading back how each one is going.

Rules that hold whatever the caller does: a day can only be logged for a practice that was
due that day, not before it started, not after it ended, and not more than a day ahead
(so a user ahead of UTC can still log their own today).
"""

import uuid
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.db.practice_models import PracticeAssignment, PracticeLog
from app.practices.catalogue import get_practice
from app.practices.model import LogStatus, Practice
from app.practices.placement import is_due
from app.practices.progress import Progress, progress


class LogError(Exception):
    """A log the rules refuse. The route turns this into a 409."""


def today_utc() -> date:
    return datetime.now(UTC).date()


def _practice(row: PracticeAssignment) -> Practice:
    practice = get_practice(row.practice_slug)
    if practice is None:
        raise LogError("This practice is no longer in the catalogue, so it cannot be logged.")
    return practice


def _check_day(row: PracticeAssignment, practice: Practice, day: date) -> None:
    if day > today_utc() + timedelta(days=1):
        raise LogError("A day in the future cannot be logged yet.")
    if day < row.started_on:
        raise LogError("That day is before this practice started.")
    if row.ended_on is not None and day > row.ended_on:
        raise LogError("That day is after this practice ended.")
    if not is_due(practice.cadence, row.started_on, day):
        raise LogError("This practice was not due that day.")


def get_log(db: Session, row: PracticeAssignment, day: date) -> PracticeLog | None:
    return db.scalar(
        select(PracticeLog).where(PracticeLog.assignment_id == row.id, PracticeLog.day == day)
    )


def log_day(
    db: Session, row: PracticeAssignment, day: date, status: LogStatus, reason: str | None
) -> PracticeLog:
    """Record one day, replacing anything logged for that day before."""
    _check_day(row, _practice(row), day)
    log = get_log(db, row, day)
    if log is None:
        log = PracticeLog(user_id=row.user_id, assignment_id=row.id, day=day, status=status)
        db.add(log)
    log.status = status
    # A reason only makes sense for a skip; a done day never keeps an old one.
    log.reason = reason if status is LogStatus.SKIPPED else None
    db.commit()
    db.refresh(log)
    return log


def delete_log(db: Session, row: PracticeAssignment, day: date) -> bool:
    log = get_log(db, row, day)
    if log is None:
        return False
    db.delete(log)
    db.commit()
    return True


def logs_for(db: Session, row: PracticeAssignment) -> dict[date, LogStatus]:
    rows = db.scalars(select(PracticeLog).where(PracticeLog.assignment_id == row.id))
    return {log.day: log.status for log in rows}


def progress_for(db: Session, row: PracticeAssignment, today: date) -> Progress:
    return progress(_practice(row).cadence, row.started_on, logs_for(db, row), today)


def delete_for_assignments(db: Session, assignment_ids: list[uuid.UUID]) -> None:
    """Remove the logs of assignments about to be deleted. The caller commits."""
    if assignment_ids:
        db.execute(delete(PracticeLog).where(PracticeLog.assignment_id.in_(assignment_ids)))
