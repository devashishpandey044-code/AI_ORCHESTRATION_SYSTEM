"""The numbers behind the motivation charts: one read-only route, no model involved."""

import uuid
from datetime import UTC, date, datetime

from fastapi import APIRouter, Query
from pydantic import BaseModel

from app.api.deps import CurrentUser, DbSession
from app.practices.pacing import AssignmentStatus
from app.practices.stats import DEFAULT_WEEKS, MAX_WEEKS, PracticeSeries, WeekPoint
from app.services import practice_stats as service

router = APIRouter(prefix="/stats", tags=["stats"])


class DayOut(BaseModel):
    day: date
    due: int
    done: int
    skipped: int


class WeekOut(BaseModel):
    week_start: date
    due: int
    done: int
    rate: float | None


class PracticeOut(BaseModel):
    assignment_id: uuid.UUID
    obstacle_id: uuid.UUID
    slug: str
    title: str
    status: AssignmentStatus
    weeks: list[WeekOut]
    due_total: int
    done_total: int
    streak: int


class ProblemOut(BaseModel):
    obstacle_id: uuid.UUID
    text: str | None
    status: str | None
    assignment_ids: list[uuid.UUID]
    completed: int
    due_total: int
    done_total: int


class SummaryOut(BaseModel):
    done_total: int
    due_total: int
    this_week: WeekOut
    last_week: WeekOut
    best_week: WeekOut | None
    full_days_streak: int
    completed: int


class StatsOut(BaseModel):
    start: date
    end: date
    days: list[DayOut]
    weeks: list[WeekOut]
    practices: list[PracticeOut]
    problems: list[ProblemOut]
    summary: SummaryOut


def _week(w: WeekPoint) -> WeekOut:
    return WeekOut(week_start=w.week_start, due=w.due, done=w.done, rate=w.rate)


def _practice(s: PracticeSeries) -> PracticeOut:
    return PracticeOut(
        assignment_id=s.held.id,
        obstacle_id=s.held.obstacle_id,
        slug=s.held.slug,
        title=s.held.title,
        status=s.held.status,
        weeks=[_week(w) for w in s.weeks],
        due_total=s.due_total,
        done_total=s.done_total,
        streak=s.streak,
    )


@router.get("/practices", response_model=StatsOut)
def practice_stats(
    user: CurrentUser,
    db: DbSession,
    today: date | None = None,
    weeks: int = Query(DEFAULT_WEEKS, ge=1, le=MAX_WEEKS),
) -> StatsOut:
    """A heatmap, weekly done rates, per-problem progress and headline numbers."""
    stats, obstacles = service.load(db, user.id, today or datetime.now(UTC).date(), weeks)
    s = stats.summary
    return StatsOut(
        start=stats.start,
        end=stats.end,
        days=[DayOut(day=c.day, due=c.due, done=c.done, skipped=c.skipped) for c in stats.days],
        weeks=[_week(w) for w in stats.weeks],
        practices=[_practice(p) for p in stats.practices],
        problems=[
            ProblemOut(
                obstacle_id=p.obstacle_id,
                text=obstacles[p.obstacle_id].text if p.obstacle_id in obstacles else None,
                status=obstacles[p.obstacle_id].status.value
                if p.obstacle_id in obstacles
                else None,
                assignment_ids=[x.held.id for x in p.practices],
                completed=p.completed,
                due_total=p.due_total,
                done_total=p.done_total,
            )
            for p in stats.problems
        ],
        summary=SummaryOut(
            done_total=s.done_total,
            due_total=s.due_total,
            this_week=_week(s.this_week),
            last_week=_week(s.last_week),
            best_week=_week(s.best_week) if s.best_week else None,
            full_days_streak=s.full_days_streak,
            completed=s.completed,
        ),
    )
