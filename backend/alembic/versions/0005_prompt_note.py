"""AIでまとめたプロンプトの説明"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"


def upgrade():
    op.add_column("prompts", sa.Column("note", sa.Text, nullable=False, server_default=""))


def downgrade():
    op.drop_column("prompts", "note")
