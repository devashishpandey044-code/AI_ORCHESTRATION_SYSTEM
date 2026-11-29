"""Add practice assignments (Week 8 Day 2)

Revision ID: e71b7eb20981
Revises: 8e1aad506fd0
Create Date: 2026-11-29 12:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e71b7eb20981"
down_revision: str | None = "8e1aad506fd0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_OPEN = sa.text("status IN ('active', 'paused')")


def upgrade() -> None:
    op.create_table(
        "practice_assignments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("obstacle_id", sa.Uuid(), nullable=False),
        sa.Column("practice_slug", sa.String(length=60), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "active",
                "paused",
                "completed",
                "dropped",
                name="assignmentstatus",
                native_enum=False,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("started_on", sa.Date(), nullable=False),
        sa.Column("ended_on", sa.Date(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "ended_on IS NULL OR ended_on >= started_on", name="ck_practice_assignments_dates"
        ),
        sa.ForeignKeyConstraint(["obstacle_id"], ["obstacles.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_practice_assignments_user_status",
        "practice_assignments",
        ["user_id", "status"],
        unique=False,
    )
    op.create_index(
        "uq_practice_assignments_one_open_per_obstacle",
        "practice_assignments",
        ["obstacle_id"],
        unique=True,
        postgresql_where=_OPEN,
        sqlite_where=_OPEN,
    )


def downgrade() -> None:
    op.drop_index(
        "uq_practice_assignments_one_open_per_obstacle", table_name="practice_assignments"
    )
    op.drop_index("ix_practice_assignments_user_status", table_name="practice_assignments")
    op.drop_table("practice_assignments")
