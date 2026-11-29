"""Routes for logging a practice day by day and seeing how it is going.

A reason for a skip is the user's own words, so it gets the same crisis check as every
other free-text field: if it fires, nothing is saved and support is shown instead.
"""

import uuid
from datetime import date

from fastapi import APIRouter, HTTPException, Response

from app.api.deps import CurrentUser, DbSession
from app.api.practice_assignments import to_out
from app.safety.crisis import check_text
from app.schemas.practice import DayOut, LogIn, LogRecord, LogSaved, ProgressOut
from app.services import practice_logs as service
from app.services.practice_assignments import get_assignment
from app.services.safety import safety_stop

router = APIRouter(prefix="/assignments", tags=["practices"])

READY = (
    "Done on most due days for a whole window: this has stuck. Mark it complete when you "
    "are ready, and its step-up opens."
)
NOT_YET = "Keep going: a practice is ready once it is done on 70% of due days for a full window."


def _assignment(db, user, assignment_id: uuid.UUID):
    row = get_assignment(db, user.id, assignment_id)
    if row is None:
        raise HTTPException(404, "Practice not found")
    return row


@router.put("/{assignment_id}/logs/{day}", response_model=LogSaved)
def log_day(
    assignment_id: uuid.UUID, day: date, payload: LogIn, user: CurrentUser, db: DbSession
) -> LogSaved:
    """Record whether a practice was done on a day. Logging the same day again replaces it."""
    row = _assignment(db, user, assignment_id)
    if payload.reason:
        check = check_text(payload.reason)
        if check.triggered:
            return LogSaved(safety=safety_stop(db, surface="practice_logs", check=check))
    try:
        log = service.log_day(db, row, day, payload.status, payload.reason)
    except service.LogError as error:
        raise HTTPException(409, str(error)) from None
    return LogSaved(log=LogRecord.model_validate(log))


@router.delete("/{assignment_id}/logs/{day}", status_code=204)
def delete_log(assignment_id: uuid.UUID, day: date, user: CurrentUser, db: DbSession) -> Response:
    row = _assignment(db, user, assignment_id)
    if not service.delete_log(db, row, day):
        raise HTTPException(404, "Nothing logged for that day")
    return Response(status_code=204)


@router.get("/{assignment_id}/progress", response_model=ProgressOut)
def read_progress(
    assignment_id: uuid.UUID, user: CurrentUser, db: DbSession, today: date | None = None
) -> ProgressOut:
    """The recent window, the streak, and whether the practice has stuck."""
    row = _assignment(db, user, assignment_id)
    try:
        p = service.progress_for(db, row, today or service.today_utc())
    except service.LogError as error:
        raise HTTPException(409, str(error)) from None
    return ProgressOut(
        assignment=to_out(row),
        days=[DayOut(day=e.day, due=e.due, status=e.status) for e in p.days],
        due_in_window=p.due_in_window,
        done_in_window=p.done_in_window,
        streak=p.streak,
        grace_used=p.grace_used,
        full_window=p.full_window,
        ready=p.ready,
        message=READY if p.ready else NOT_YET,
    )
