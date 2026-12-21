from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    pass


def _create_engine():
    settings = get_settings()
    connect_args = (
        {"check_same_thread": False}
        if settings.signet_database_url.startswith("sqlite")
        else {}
    )
    return create_engine(settings.signet_database_url, connect_args=connect_args)


engine = _create_engine()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def init_db() -> None:
    from sqlalchemy import text
    from app.db import models  # noqa: F401

    Base.metadata.create_all(bind=engine)
    if engine.dialect.name == "sqlite":
        with engine.begin() as conn:
            cols = {row[1] for row in conn.execute(text("PRAGMA table_info(analyses)")).fetchall()}
            if "perceptual_hash" not in cols:
                conn.execute(text("ALTER TABLE analyses ADD COLUMN perceptual_hash VARCHAR(32)"))


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
