"""荒れるレースの選び方の版もDBに置き、試す版（挑戦）の印を付ける（ADR 0016）。"""

import sqlalchemy as sa
from alembic import op

revision = "0013"
down_revision = "0012"


def upgrade():
    op.add_column("prompts", sa.Column("challenger", sa.Boolean, nullable=False, server_default=sa.false()))


def downgrade():
    op.drop_column("prompts", "challenger")
