from .models import Base, Entry, SessionLocal, Setting, User, engine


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


__all__ = ["Base", "Entry", "SessionLocal", "Setting", "User", "engine", "get_setting", "set_setting"]
