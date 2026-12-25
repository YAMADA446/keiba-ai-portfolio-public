"""プロンプトの版の番号・元にした版・理由・種類と、採点に使った版（ADR 0009）。"""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"


def upgrade():
    op.add_column("prompts", sa.Column("kind", sa.Text, nullable=False, server_default="予想"))
    op.add_column("prompts", sa.Column("version", sa.Integer, nullable=True))
    op.add_column("prompts", sa.Column("parent_id", sa.Integer, sa.ForeignKey("prompts.id"), nullable=True))
    op.add_column("prompts", sa.Column("reason", sa.Text, nullable=False, server_default=""))
    # 今までの行は、取り込んだ順に番号を付ける
    op.execute(
        "UPDATE prompts SET version = n.v FROM "
        "(SELECT id, ROW_NUMBER() OVER (PARTITION BY kind ORDER BY id) AS v FROM prompts) n "
        "WHERE prompts.id = n.id"
    )
    op.alter_column("prompts", "version", nullable=False)
    op.create_unique_constraint("prompts_kind_version", "prompts", ["kind", "version"])
    # 保存済みの採点には付けない（保存した採点を変えない）。新しい採点から入る
    op.add_column("predictions", sa.Column("prompt_id", sa.Integer, sa.ForeignKey("prompts.id"), nullable=True))


def downgrade():
    op.drop_column("predictions", "prompt_id")
    op.drop_constraint("prompts_kind_version", "prompts")
    op.drop_column("prompts", "reason")
    op.drop_column("prompts", "parent_id")
    op.drop_column("prompts", "version")
    op.drop_column("prompts", "kind")
