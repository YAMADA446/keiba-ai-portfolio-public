"""プロンプトのマイナーバージョン（v7.1 など。ADR 0019）。今までの版は、すべてメイン（0）。"""

import sqlalchemy as sa
from alembic import op

revision = "0015"
down_revision = "0014"


def upgrade():
    op.add_column("prompts", sa.Column("minor", sa.Integer, nullable=False, server_default="0"))
    op.drop_constraint("prompts_kind_version", "prompts")
    op.create_unique_constraint("prompts_kind_version", "prompts", ["kind", "version", "minor"])


def downgrade():
    # マイナーバージョンが残っていると、番号が重なるので戻せない（版を勝手に消さない）
    op.drop_constraint("prompts_kind_version", "prompts")
    op.create_unique_constraint("prompts_kind_version", "prompts", ["kind", "version"])
    op.drop_column("prompts", "minor")
