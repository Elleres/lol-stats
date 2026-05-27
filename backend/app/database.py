"""Database connection, session lifecycle, and schema initialization."""

from collections.abc import Generator

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.models.base import Base
from app.settings import DATA_DIR, get_database_url

DATABASE_URL = get_database_url()
PARTIDA_SQLITE_COLUMNS = {
    "data_version": "VARCHAR(16)",
    "platform_id": "VARCHAR(16)",
    "game_id": "BIGINT",
    "game_name": "VARCHAR(128)",
    "game_version": "VARCHAR(64)",
    "map_id": "INTEGER",
    "game_start_timestamp": "DATETIME",
    "game_end_timestamp": "DATETIME",
    "end_of_game_result": "VARCHAR(64)",
    "tournament_code": "VARCHAR(128)",
    "champion_id": "INTEGER",
    "champion_level": "INTEGER",
    "team_id": "INTEGER",
    "team_position": "VARCHAR(32)",
    "individual_position": "VARCHAR(32)",
    "total_minions_killed": "INTEGER",
    "neutral_minions_killed": "INTEGER",
    "gold_earned": "INTEGER",
    "total_damage_dealt_to_champions": "INTEGER",
    "total_damage_taken": "INTEGER",
    "vision_score": "INTEGER",
    "wards_placed": "INTEGER",
    "wards_killed": "INTEGER",
    "item0": "INTEGER",
    "item1": "INTEGER",
    "item2": "INTEGER",
    "item3": "INTEGER",
    "item4": "INTEGER",
    "item5": "INTEGER",
    "item6": "INTEGER",
}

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
    _apply_sqlite_lightweight_migrations()


def _apply_sqlite_lightweight_migrations() -> None:
    """
    Adds newly introduced nullable columns to an existing local SQLite database.

    Parameters:
    ----------
    None

    Returns:
    -------
    None
        The function updates the local SQLite schema when required.
    """
    if not DATABASE_URL.startswith("sqlite"):
        return

    with engine.begin() as connection:
        existing_columns = {
            row["name"]
            for row in connection.execute(text("PRAGMA table_info(partidas)")).mappings().all()
        }
        for column_name, column_type in PARTIDA_SQLITE_COLUMNS.items():
            if column_name not in existing_columns:
                connection.execute(text(f"ALTER TABLE partidas ADD COLUMN {column_name} {column_type}"))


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
