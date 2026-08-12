from pathlib import Path

from sqlalchemy import text

from .models import Base, Entry, SessionLocal, Setting, User, engine

SCHEMA_SQL_PATH = Path(__file__).parent / "schema.sql"


def apply_schema() -> None:
    """Idempotently create/migrate tables. Safe to call on every process startup."""
    sql = SCHEMA_SQL_PATH.read_text()
    with engine.begin() as conn:
        for statement in sql.split(";"):
            statement = statement.strip()
            if statement:
                conn.execute(text(statement))


def get_setting(session, key: str, default: str | None = None) -> str | None:
    row = session.get(Setting, key)
    return row.value if row else default


def set_setting(session, key: str, value: str) -> None:
    row = session.get(Setting, key)
    if row:
        row.value = value
    else:
        session.add(Setting(key=key, value=value))
    session.commit()


__all__ = [
    "Base",
    "Entry",
    "SessionLocal",
    "Setting",
    "User",
    "apply_schema",
    "engine",
    "get_setting",
    "set_setting",
]
