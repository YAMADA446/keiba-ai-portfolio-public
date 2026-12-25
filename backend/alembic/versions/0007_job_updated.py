"""処理の更新日時。

どのプログラムが書いても付くように、PostgreSQLのトリガーで付ける。
起動したままの古い worker が進み具合を書いたときも、更新日時が変わる。
"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"


def upgrade():
    op.add_column(
        "jobs",
        sa.Column("updated", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.execute("UPDATE jobs SET updated = created")
    op.execute(
        """
        CREATE FUNCTION jobs_touch() RETURNS trigger AS $$
        BEGIN
          NEW.updated := now();
          RETURN NEW;
        END;
        $$ LANGUAGE plpgsql
        """
    )
    op.execute("CREATE TRIGGER jobs_touch BEFORE UPDATE ON jobs FOR EACH ROW EXECUTE FUNCTION jobs_touch()")


def downgrade():
    op.execute("DROP TRIGGER jobs_touch ON jobs")
    op.execute("DROP FUNCTION jobs_touch()")
    op.drop_column("jobs", "updated")
