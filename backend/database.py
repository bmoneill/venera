"""Database engine, session factory and declarative base."""

import os
from typing import Iterator, Optional

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .paths import DEFAULT_DATA_DIR


def _database_url(configured: Optional[str]) -> str:
    """Return the database URL to use.

    Args:
        configured: The value of ``DATABASE_URL``, or ``None`` if it is
            not set.

    Returns:
        ``configured`` if it is set. Otherwise the URL of a SQLite file in
        the default data directory, which is created if it is missing,
        because SQLite does not create directories.
    """
    if configured is not None:
        return configured
    DEFAULT_DATA_DIR.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{DEFAULT_DATA_DIR / 'venera.db'}"


DATABASE_URL: str = _database_url(os.getenv("DATABASE_URL"))

# Database errors quote the query parameters by default, which would put the
# place names users type into the log.
engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False},
    hide_parameters=True,
)

SessionLocal = sessionmaker(  # pylint: disable=invalid-name
    autocommit=False, autoflush=False, bind=engine
)


class Base(DeclarativeBase):  # pylint: disable=too-few-public-methods
    """Declarative base class of the ORM models."""


def get_db() -> Iterator[Session]:
    """Yield a database session and close it afterwards.

    Yields:
        A session bound to the application database.
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
