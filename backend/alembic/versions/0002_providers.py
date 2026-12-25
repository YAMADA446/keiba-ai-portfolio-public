"""AIの種類と、結果を入れた時刻"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade():
    op.add_column("predictions", sa.Column("provider", sa.Text, nullable=False, server_default="claude"))
    op.add_column(
        "results", sa.Column("created", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())
    )


def downgrade():
    op.drop_column("results", "created")
    op.drop_column("predictions", "provider")
