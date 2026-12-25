"""答え合わせと反省の動画に、頼んだときの成績と反省の写しを残す（ADR 0017）。"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0014"
down_revision = "0013"


def upgrade():
    op.add_column("videos", sa.Column("review", sa.JSON().with_variant(JSONB, "postgresql"), nullable=True))


def downgrade():
    op.drop_column("videos", "review")
