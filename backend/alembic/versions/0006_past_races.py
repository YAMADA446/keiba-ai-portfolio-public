"""過去のレース結果（ADR 0007）"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0006"
down_revision = "0005"


def upgrade():
    op.create_table(
        "past_races",
        sa.Column("key", sa.Text, primary_key=True),
        sa.Column("date", sa.Text, nullable=False, index=True),
        sa.Column("venue", sa.Text, nullable=False),
        sa.Column("number", sa.Integer, nullable=False),
        sa.Column("cname", sa.Text, nullable=False),
        sa.Column("data", JSONB, nullable=False),
        sa.Column("trifecta", sa.Integer),
        sa.Column("odds", JSONB),
        sa.Column("fetched", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "past_months",
        sa.Column("ym", sa.Text, primary_key=True),
        sa.Column("cname", sa.Text, nullable=False, server_default=""),
        sa.Column("races", sa.Integer, nullable=False, server_default="0"),
        sa.Column("done", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("odds", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("finished", sa.DateTime(timezone=True)),
    )


def downgrade():
    op.drop_table("past_months")
    op.drop_table("past_races")
