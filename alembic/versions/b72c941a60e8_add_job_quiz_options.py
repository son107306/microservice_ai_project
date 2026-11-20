
"""Add difficulty, focus topics and custom prompt to jobs.

Revision ID: b72c941a60e8
Revises: 98e0bbb3ce26
"""

from alembic import op
import sqlalchemy as sa


revision = "b72c941a60e8"
down_revision = "98e0bbb3ce26"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "jobs",
        sa.Column(
            "difficulty",
            sa.String(length=20),
            nullable=False,
            server_default="progressive",
        ),
    )

    op.add_column(
        "jobs",
        sa.Column(
            "focus_topics",
            sa.Text(),
            nullable=True,
        ),
    )

    op.add_column(
        "jobs",
        sa.Column(
            "custom_prompt",
            sa.Text(),
            nullable=True,
        ),
    )


def downgrade():
    op.drop_column("jobs", "custom_prompt")
    op.drop_column("jobs", "focus_topics")
    op.drop_column("jobs", "difficulty")
