"""確定した買い目のオッズ（ADR 0028）。"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0020"
down_revision = "0019"


def upgrade():
    op.create_table(
        "ticket_odds",
        sa.Column("plan_id", sa.Integer, sa.ForeignKey("day_plans.id"), primary_key=True),
        sa.Column("race_id", sa.Integer, sa.ForeignKey("races.id"), primary_key=True),
        sa.Column("odds", JSONB, nullable=False),
        sa.Column("as_of", sa.String, nullable=False, server_default=""),
        sa.Column("fetched", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )


def downgrade():
    op.drop_table("ticket_odds")
