"""最初のテーブル"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0001"
down_revision = None


def ID():
    return sa.Column("id", sa.Integer, primary_key=True)


def TS(n):
    return sa.Column(n, sa.DateTime(timezone=True), nullable=False)


def S(n, **k):
    return sa.Column(n, sa.Text, nullable=False, **k)


def J(n, null=False):
    return sa.Column(n, JSONB, nullable=null)


def upgrade():
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table(
        "races", ID(), S("key", unique=True), S("date", index=True), J("data"), S("markdown"), S("cname"), TS("updated")
    )
    op.create_table(
        "predictions",
        ID(),
        sa.Column("race_id", sa.Integer, sa.ForeignKey("races.id"), nullable=False, index=True),
        J("race_data"),
        J("judgments"),
        J("scored"),
        S("prompt_hash"),
        S("model"),
        S("input_text"),
        J("usage"),
        J("popularity", True),
        J("cancelled"),
        J("plan", True),
        J("volatility", True),
        S("explanation"),
        TS("created"),
    )
    op.create_table(
        "jobs", ID(), S("kind"), J("payload"), S("status", index=True), S("progress"), S("error"), TS("created")
    )
    op.create_table(
        "results",
        sa.Column("race_id", sa.Integer, sa.ForeignKey("races.id"), primary_key=True),
        J("outcome"),
        sa.Column("prediction_id", sa.Integer, sa.ForeignKey("predictions.id")),
        *[sa.Column(n, sa.Integer, nullable=False) for n in ("actual_stake", "actual_payout", "actual_refund")],
        S("note"),
    )


def downgrade():
    for t in ("results", "jobs", "predictions", "races"):
        op.drop_table(t)
