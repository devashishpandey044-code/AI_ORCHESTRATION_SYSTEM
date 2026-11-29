"""Load what the motivation charts need for one user and hand it to app.practices.stats."""

import uuid
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.intake_models import Obstacle
from app.db.practice_models import PracticeLog
from app.practices.catalogue import get_practice
from app.practices.model import LogStatus
from app.practices.stats import Held, Stats, build
from app.services.practice_assignments import list_assignments


def load(
    db: Session, user_id: uuid.UUID, today: date, weeks: int
) -> tuple[Stats, dict[uuid.UUID, Obstacle]]:
    """The stats, and the user's problems they refer to (for their text and status)."""
    held = []
    for row in list_assignments(db, user_id):
        practice = get_practice(row.practice_slug)
        if practice is None:  # left the catalogue: its history stays, but it is not charted
            continue
        held.append(
            Held(
                id=row.id,
                obstacle_id=row.obstacle_id,
                slug=row.practice_slug,
                title=practice.title,
                cadence=practice.cadence,
                status=row.status,
                started_on=row.started_on,
                ended_on=row.ended_on,
            )
        )
    logs: dict[uuid.UUID, dict[date, LogStatus]] = {}
    for log in db.scalars(select(PracticeLog).where(PracticeLog.user_id == user_id)):
        logs.setdefault(log.assignment_id, {})[log.day] = log.status
    wanted = {h.obstacle_id for h in held}
    obstacles = {}
    if wanted:
        rows = db.scalars(
            select(Obstacle).where(Obstacle.user_id == user_id, Obstacle.id.in_(wanted))
        )
        obstacles = {o.id: o for o in rows}
    return build(held, logs, today, weeks), obstacles
