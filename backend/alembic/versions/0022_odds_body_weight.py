"""オッズのページにある当日の馬体重を、オッズと一緒に残す（ADR 0008 の追記）。荒れるレースを選ぶ材料だけに使う。"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0022"
down_revision = "0021"


def upgrade():
    # 空（NULL）は、この列ができる前に読んだオッズ。馬体重は読んでいない
    op.add_column("odds", sa.Column("body", JSONB, nullable=True))


def downgrade():
    op.drop_column("odds", "body")
