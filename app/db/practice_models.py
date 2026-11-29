"""The tables for practices a user has taken on, and the days they logged them.

One row per practice per problem, kept after it ends, so the history of what was tried
and what stuck stays true. The practice itself lives in code (app/practices/catalogue.py),
so practice_slug is not a foreign key, the same way an intake answer's question_key is not.

The one-open-practice-per-problem rule is enforced twice: by app/practices/pacing.py,
which explains the refusal, and by a partial unique index here, which holds even if two
requests race past the service at the same moment.
"""

import uuid
from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.models import _enum
from app.practices.model import LogStatus
from app.practices.pacing import AssignmentStatus

_OPEN = text("status IN ('active', 'paused')")


class PracticeAssignment(Base):
    __tablename__ = "practice_assignments"
    __table_args__ = (
        CheckConstraint(
            "ended_on IS NULL OR ended_on >= started_on", name="ck_practice_assignments_dates"
        ),
        Index("ix_practice_assignments_user_status", "user_id", "status"),
        Index(
            "uq_practice_assignments_one_open_per_obstacle",
            "obstacle_id",
            unique=True,
            postgresql_where=_OPEN,
            sqlite_where=_OPEN,
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"))
    obstacle_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("obstacles.id", ondelete="CASCADE")
    )
    practice_slug: Mapped[str] = mapped_column(String(60))
    status: Mapped[AssignmentStatus] = mapped_column(
        _enum(AssignmentStatus), default=AssignmentStatus.ACTIVE
    )
    started_on: Mapped[date] = mapped_column(Date)
    ended_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class PracticeLog(Base):
    """Whether a practice was done on one day. One row per practice per day, replaced on edit.

    user_id is stored as well as assignment_id so that export and account deletion can find
    every row directly, without relying on the database to cascade.
    """

    __tablename__ = "practice_logs"
    __table_args__ = (
        UniqueConstraint("assignment_id", "day", name="uq_practice_logs_assignment_day"),
        Index("ix_practice_logs_user_day", "user_id", "day"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"))
    assignment_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("practice_assignments.id", ondelete="CASCADE")
    )
    day: Mapped[date] = mapped_column(Date)
    status: Mapped[LogStatus] = mapped_column(_enum(LogStatus))
    reason: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
