from sqlalchemy import create_engine, event
from sqlalchemy.orm import declarative_base, sessionmaker

from app.core.config import settings

# check_same_thread — только для SQLite: для других СУБД этот параметр
# приводит к ошибке при создании движка.
_connect_args = (
    {"check_same_thread": False, "timeout": 30}
    if settings.DATABASE_URL.startswith("sqlite")
    else {}
)

engine = create_engine(settings.DATABASE_URL, connect_args=_connect_args)


@event.listens_for(engine, "connect")
def _apply_sqlite_pragmas(dbapi_connection, _connection_record) -> None:
    """Прагмы, без которых SQLite ведёт себя небезопасно и неконкурентно.

    foreign_keys=ON   — иначе внешние ключи из миграций декоративны:
                        песню с несуществующим user_id можно вставить.
    journal_mode=WAL  — читатели не блокируют писателя (по умолчанию
                        «delete»-журнал сериализует доступ).
    busy_timeout      — вместо мгновенной ошибки «database is locked»
                        соединение ждёт освобождения блокировки.
    synchronous=NORMAL — безопасный и быстрый режим в связке с WAL.
    """
    if engine.dialect.name != "sqlite":
        return

    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=30000")
        cursor.execute("PRAGMA synchronous=NORMAL")
    finally:
        cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
