"""読み方のアクセント（ADR 0027）。空なら、前と同じく VOICEVOX に任せる。"""

import sqlalchemy as sa
from alembic import op

revision = "0019"
down_revision = "0018"


def upgrade():
    op.add_column("video_readings", sa.Column("accent", sa.Integer, nullable=True))


def downgrade():
    op.drop_column("video_readings", "accent")
