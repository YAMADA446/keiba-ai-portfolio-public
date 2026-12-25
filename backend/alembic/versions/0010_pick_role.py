"""荒れるレースを選んだ記録に、本命（今の版）か挑戦（試す版）かを残す（ADR 0010）。"""

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"


def upgrade():
    op.add_column("race_picks", sa.Column("role", sa.Text, nullable=False, server_default="本命"))


def downgrade():
    op.drop_column("race_picks", "role")
