"""YouTube へのアップ（ADR 0012）。"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0012"
down_revision = "0011"


def upgrade():
    op.create_table(
        "youtube_settings",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("channel_id", sa.Text, nullable=False, server_default=""),
        sa.Column("title_template", sa.Text, nullable=False, server_default="{title}"),
        sa.Column("tags", JSONB, nullable=False, server_default="[]"),
        sa.Column("privacy", sa.Text, nullable=False, server_default="private"),
        sa.Column("category", sa.Text, nullable=False, server_default="17"),
        sa.Column("playlists", JSONB, nullable=False, server_default="[]"),
        sa.Column("playlist_prediction", sa.Text, nullable=False, server_default=""),
        sa.Column("playlist_results", sa.Text, nullable=False, server_default=""),
        sa.Column("updated", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "youtube_uploads",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("video_id", sa.Integer, sa.ForeignKey("videos.id"), nullable=False, index=True),
        sa.Column("channel_id", sa.Text, nullable=False),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("description", sa.Text, nullable=False),
        sa.Column("tags", JSONB, nullable=False, server_default="[]"),
        sa.Column("privacy", sa.Text, nullable=False),
        sa.Column("category", sa.Text, nullable=False, server_default="17"),
        sa.Column("playlist_id", sa.Text, nullable=False, server_default=""),
        sa.Column("status", sa.Text, nullable=False, server_default="待ち"),
        sa.Column("youtube_id", sa.Text, nullable=False, server_default=""),
        sa.Column("note", sa.Text, nullable=False, server_default=""),
        sa.Column("created", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )


def downgrade():
    op.drop_table("youtube_uploads")
    op.drop_table("youtube_settings")
