"""Database connection, session lifecycle, and schema initialization."""

from collections.abc import Generator

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app import models as _models  # noqa: F401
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
JOGADOR_SQLITE_COLUMNS = {
    "mock_on_loss": "BOOLEAN NOT NULL DEFAULT 0",
    "discord_user_ids": "JSON NOT NULL DEFAULT '[]'",
}
JOGO_AO_VIVO_NOTIFICACAO_SQLITE_COLUMNS = {
    "loss_mock_status": "VARCHAR(32) NOT NULL DEFAULT 'pending'",
    "loss_mock_check_count": "INTEGER NOT NULL DEFAULT 0",
    "loss_mock_last_error": "VARCHAR(512)",
    "loss_mock_payload": "JSON",
    "loss_mock_checked_at": "DATETIME",
    "loss_mock_notified_at": "DATETIME",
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
        _deduplicate_jogadores_sqlite(connection)
        connection.execute(
            text(
                "CREATE UNIQUE INDEX IF NOT EXISTS ux_jogadores_riot_id_platform "
                "ON jogadores (lower(game_name), lower(tag_line), lower(platform_route))"
            )
        )
        connection.execute(
            text(
                "CREATE UNIQUE INDEX IF NOT EXISTS ux_jogadores_riot_id_platform_spaceless "
                "ON jogadores ("
                "lower(replace(game_name, ' ', '')), "
                "lower(replace(tag_line, ' ', '')), "
                "lower(platform_route)"
                ")"
            )
        )
        jogador_columns = {
            row["name"]
            for row in connection.execute(text("PRAGMA table_info(jogadores)")).mappings().all()
        }
        for column_name, column_type in JOGADOR_SQLITE_COLUMNS.items():
            if column_name not in jogador_columns:
                connection.execute(text(f"ALTER TABLE jogadores ADD COLUMN {column_name} {column_type}"))

        notificacao_columns = {
            row["name"]
            for row in connection.execute(text("PRAGMA table_info(jogo_ao_vivo_notificacoes)")).mappings().all()
        }
        for column_name, column_type in JOGO_AO_VIVO_NOTIFICACAO_SQLITE_COLUMNS.items():
            if column_name not in notificacao_columns:
                connection.execute(
                    text(f"ALTER TABLE jogo_ao_vivo_notificacoes ADD COLUMN {column_name} {column_type}")
                )

        existing_columns = {
            row["name"]
            for row in connection.execute(text("PRAGMA table_info(partidas)")).mappings().all()
        }
        for column_name, column_type in PARTIDA_SQLITE_COLUMNS.items():
            if column_name not in existing_columns:
                connection.execute(text(f"ALTER TABLE partidas ADD COLUMN {column_name} {column_type}"))


def _deduplicate_jogadores_sqlite(connection) -> None:
    """
    Collapses duplicate tracked players before creating uniqueness indexes.

    Parameters:
    ----------
    connection : Connection
        Active SQLAlchemy database connection.

    Returns:
    -------
    None
        Duplicate player rows are merged into the newest row for each Riot ID,
        ignoring letter case and spacing in Riot ID name/tag fields.
    """
    rows = connection.execute(
        text(
            """
            SELECT id, game_name, tag_line, platform_route
            FROM jogadores
            ORDER BY updated_at DESC, id DESC
            """
        )
    ).mappings().all()

    jogador_ids_por_riot_id: dict[tuple[str, str, str], list[int]] = {}
    for row in rows:
        riot_id_key = (
            _normalizar_riot_id_parte_sqlite(row["game_name"]),
            _normalizar_riot_id_parte_sqlite(row["tag_line"]),
            str(row["platform_route"] or "").strip().casefold(),
        )
        jogador_ids_por_riot_id.setdefault(riot_id_key, []).append(row["id"])

    for ids in jogador_ids_por_riot_id.values():
        if len(ids) < 2:
            continue
        keeper_id = ids[0]
        for duplicate_id in ids[1:]:
            _merge_duplicate_jogador_sqlite(connection, duplicate_id, keeper_id)


def _normalizar_riot_id_parte_sqlite(value: str | None) -> str:
    """
    Normalizes one Riot ID segment for duplicate detection in SQLite.

    Parameters:
    ----------
    value : str | None
        Game name or tag line value read from the local SQLite database.

    Returns:
    -------
    str
        Canonical comparison key with whitespace removed and case folded.
    """
    return "".join(str(value or "").split()).casefold()


def _merge_duplicate_jogador_sqlite(connection, duplicate_id: int, keeper_id: int) -> None:
    """
    Moves duplicate player-owned rows into the kept player row.

    Parameters:
    ----------
    connection : Connection
        Active SQLAlchemy database connection.
    duplicate_id : int
        Player row that will be removed.
    keeper_id : int
        Player row that will keep ownership of related data.

    Returns:
    -------
    None
        Related rows are moved or discarded when they conflict.
    """
    partidas = connection.execute(
        text("SELECT id, match_id FROM partidas WHERE jogador_id = :duplicate_id"),
        {"duplicate_id": duplicate_id},
    ).mappings()
    for partida in partidas:
        existing_partida_id = connection.execute(
            text(
                """
                SELECT id
                FROM partidas
                WHERE jogador_id = :keeper_id AND match_id = :match_id
                LIMIT 1
                """
            ),
            {"keeper_id": keeper_id, "match_id": partida["match_id"]},
        ).scalar_one_or_none()
        if existing_partida_id is None:
            connection.execute(
                text("UPDATE partidas SET jogador_id = :keeper_id WHERE id = :partida_id"),
                {"keeper_id": keeper_id, "partida_id": partida["id"]},
            )
        else:
            _delete_partida_tree_sqlite(connection, partida["id"])

    notificacoes = connection.execute(
        text("SELECT id, game_id FROM jogo_ao_vivo_notificacoes WHERE jogador_id = :duplicate_id"),
        {"duplicate_id": duplicate_id},
    ).mappings()
    for notificacao in notificacoes:
        existing_notificacao_id = connection.execute(
            text(
                """
                SELECT id
                FROM jogo_ao_vivo_notificacoes
                WHERE jogador_id = :keeper_id AND game_id = :game_id
                LIMIT 1
                """
            ),
            {"keeper_id": keeper_id, "game_id": notificacao["game_id"]},
        ).scalar_one_or_none()
        if existing_notificacao_id is None:
            connection.execute(
                text("UPDATE jogo_ao_vivo_notificacoes SET jogador_id = :keeper_id WHERE id = :notificacao_id"),
                {"keeper_id": keeper_id, "notificacao_id": notificacao["id"]},
            )
        else:
            connection.execute(
                text("DELETE FROM jogo_ao_vivo_notificacoes WHERE id = :notificacao_id"),
                {"notificacao_id": notificacao["id"]},
            )

    connection.execute(text("DELETE FROM jogadores WHERE id = :duplicate_id"), {"duplicate_id": duplicate_id})


def _delete_partida_tree_sqlite(connection, partida_id: int) -> None:
    """
    Deletes one match row and normalized child rows in SQLite.

    Parameters:
    ----------
    connection : Connection
        Active SQLAlchemy database connection.
    partida_id : int
        Match row primary key to delete.

    Returns:
    -------
    None
        Child rows and the match row are deleted as a side effect.
    """
    for table_name in (
        "partida_timeline_events",
        "partida_timeline_participant_frames",
        "partida_timeline_frames",
        "partida_participantes",
        "partida_times",
    ):
        connection.execute(text(f"DELETE FROM {table_name} WHERE partida_id = :partida_id"), {"partida_id": partida_id})
    connection.execute(text("DELETE FROM partidas WHERE id = :partida_id"), {"partida_id": partida_id})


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
