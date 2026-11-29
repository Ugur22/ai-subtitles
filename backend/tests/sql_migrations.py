"""Reading SQL functions from backend/sql/migrations for the offline string checks.

A later migration may replace a function an earlier one created. live_function returns the
definition from the last migration that (re)defines it, so a check can't keep passing on a
superseded body while the live one regresses.
"""
import re
from pathlib import Path

MIGRATIONS = Path(__file__).resolve().parents[1] / "sql" / "migrations"


def _forward_migrations():
    return sorted(p for p in MIGRATIONS.glob("[0-9][0-9][0-9]_*.sql") if not p.name.endswith("_rollback.sql"))


def live_function(name: str) -> str:
    """`CREATE ... FUNCTION name(...) ... $$;` as the newest migration defining it has it."""
    pattern = re.compile(rf"CREATE (?:OR REPLACE )?FUNCTION (?:public\.)?{re.escape(name)}\(")
    for path in reversed(_forward_migrations()):
        sql = path.read_text(encoding="utf-8")
        match = pattern.search(sql)
        if match:
            body_start = sql.index("AS $$", match.start())
            return sql[match.start():sql.index("$$;", body_start + len("AS $$")) + len("$$;")]
    raise AssertionError(f"no migration defines {name}()")
