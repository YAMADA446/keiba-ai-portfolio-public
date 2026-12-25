"""過去の結果に、馬ごとの走りの中身を足し終えた月の印（ADR 0007 の追記）。中身は past_races.data に入れる。"""

import sqlalchemy as sa
from alembic import op

revision = "0021"
down_revision = "0020"


def upgrade():
    op.add_column("past_months", sa.Column("details", sa.Boolean, nullable=False, server_default=sa.false()))


def downgrade():
    op.drop_column("past_months", "details")
