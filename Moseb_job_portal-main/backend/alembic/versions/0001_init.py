"""baseline schema"""
from pathlib import Path

from alembic import op

revision = "0001"
down_revision = None

SQL_LOCAL = Path(__file__).resolve().parents[1] / "0001_init.sql"
SQL_INFRA = Path(__file__).resolve().parents[3] / "infra" / "supabase" / "migrations" / "0001_init.sql"


def upgrade() -> None:
    if SQL_LOCAL.exists():
        sql_text = SQL_LOCAL.read_text(encoding="utf-8")
    elif SQL_INFRA.exists():
        sql_text = SQL_INFRA.read_text(encoding="utf-8")
    else:
        raise FileNotFoundError("Could not find 0001_init.sql migration script")
    op.execute(sql_text)


def downgrade() -> None:
    raise NotImplementedError("baseline cannot be downgraded")
