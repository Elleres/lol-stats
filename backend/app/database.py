"""Database connection, session lifecycle, and schema initialization."""

from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.models.base import Base
from app.settings import DATA_DIR, get_database_url

DATABASE_URL = get_database_url()

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=connect_args, future=True)
SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False, future=True)


def init_db() -> None:
    """
    Creates the local database directory and ORM tables when they do not exist.

    Parameters:
    ----------
    None

    Returns:
    -------
    None
        The function performs schema initialization as a side effect.
    """
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(bind=engine)


def get_db() -> Generator[Session, None, None]:
    """
    Provides a SQLAlchemy session for a FastAPI request lifecycle.

    Parameters:
    ----------
    None

    Yields:
    ------
    Session
        A database session that is closed after the request finishes.
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
