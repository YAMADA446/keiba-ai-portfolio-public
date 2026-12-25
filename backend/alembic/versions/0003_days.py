"""1日の予想、オッズ、払戻"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0003"
down_revision = "0002"


def upgrade():
    op.create_table(
        "odds",
        sa.Column("race_id", sa.Integer, sa.ForeignKey("races.id"), primary_key=True),
        sa.Column("win", JSONB, nullable=False),
        sa.Column("cancelled", JSONB, nullable=False),
        sa.Column("fetched", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table("days", sa.Column("date", sa.Text, primary_key=True), sa.Column("win5", JSONB))
    op.create_table(
        "day_plans",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("date", sa.Text, nullable=False, index=True),
        sa.Column("config", JSONB, nullable=False),
        sa.Column("stage", sa.Text, nullable=False),
        sa.Column("message", sa.Text, nullable=False),
        sa.Column("locked", JSONB),
        sa.Column("created", sa.DateTime(timezone=True), nullable=False),
    )
    op.add_column("results", sa.Column("payouts", JSONB, nullable=False, server_default="{}"))


def downgrade():
    op.drop_column("results", "payouts")
    for t in ("day_plans", "days", "odds"):
        op.drop_table(t)
