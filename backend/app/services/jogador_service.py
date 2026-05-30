"""Business rules for player lookup and persistence."""

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.models.jogador import Jogador
from app.services.riot_api import RiotAPIClient, RiotDataProvider, regional_route_for_platform
from app.services.riot_snapshots import CurrentGameSnapshot


def listar_jogadores(db: Session) -> list[Jogador]:
    """
    Lists all tracked players ordered by creation date.

    Parameters:
    ----------
    db : Session
        Active SQLAlchemy database session.

    Returns:
    -------
    list[Jogador]
        Collection of persisted tracked players.
    """
    statement = select(Jogador).order_by(Jogador.created_at.desc())
    return list(db.scalars(statement).all())


def obter_jogador_por_id(db: Session, jogador_id: int) -> Jogador | None:
    """
    Retrieves one tracked player by local database ID.

    Parameters:
    ----------
    db : Session
        Active SQLAlchemy database session.
    jogador_id : int
        Primary key of the tracked player.

    Returns:
    -------
    Jogador | None
        Matching tracked player, or None when no record exists.
    """
    return db.get(Jogador, jogador_id)


def obter_jogador_por_riot_id(
    db: Session,
    game_name: str,
    tag_line: str,
    platform_route: str | None = None,
) -> Jogador | None:
    """
    Retrieves one tracked player by Riot ID.

    Parameters:
    ----------
    db : Session
        Active SQLAlchemy database session.
    game_name : str
        Riot ID game name.
    tag_line : str
        Riot ID tag line.
    platform_route : str | None
        Optional Riot platform route used to disambiguate accounts.

    Returns:
    -------
    Jogador | None
        Matching tracked player, or None when no record exists.
    """
    game_name_key = _normalizar_riot_id_parte(game_name)
    tag_line_key = _normalizar_riot_id_parte(tag_line)
    conditions = (
        func.replace(func.lower(Jogador.game_name), " ", "") == game_name_key,
        func.replace(func.lower(Jogador.tag_line), " ", "") == tag_line_key,
    )
    if platform_route is not None:
        conditions = (*conditions, func.lower(Jogador.platform_route) == platform_route.strip().casefold())
    statement = select(Jogador).where(*conditions).order_by(Jogador.updated_at.desc(), Jogador.id.desc())
    jogador = db.scalars(statement).first()
    if jogador is not None:
        return jogador

    fallback_conditions = ()
    if platform_route is not None:
        fallback_conditions = (func.lower(Jogador.platform_route) == platform_route.strip().casefold(),)
    fallback_statement = (
        select(Jogador).where(*fallback_conditions).order_by(Jogador.updated_at.desc(), Jogador.id.desc())
    )
    for candidato in db.scalars(fallback_statement).all():
        if (
            _normalizar_riot_id_parte(candidato.game_name) == game_name_key
            and _normalizar_riot_id_parte(candidato.tag_line) == tag_line_key
        ):
            return candidato
    return None


def sincronizar_jogador(
    db: Session,
    game_name: str,
    tag_line: str,
    platform_route: str,
    riot_client: RiotDataProvider | None = None,
    mock_on_loss: bool | None = None,
    discord_user_ids: list[str] | None = None,
) -> Jogador:
    """
    Fetches player data from Riot API and upserts it into the local database.

    Parameters:
    ----------
    db : Session
        Active SQLAlchemy database session.
    game_name : str
        Riot ID game name.
    tag_line : str
        Riot ID tag line.
    platform_route : str
        Riot platform route used for League-specific endpoints.
    riot_client : RiotDataProvider | None
        Optional injected Riot data provider for tests or custom configuration.
    mock_on_loss : bool | None
        Optional local notification preference for playful loss alerts. When
        None, the existing player setting is preserved.
    discord_user_ids : list[str] | None
        Optional Discord user IDs to mention when loss alerts are sent. When
        None, the existing association list is preserved.

    Returns:
    -------
    Jogador
        Persisted tracked player refreshed with the latest Riot metadata.
    """
    normalized_platform = platform_route.lower()
    regional_route = regional_route_for_platform(normalized_platform)
    client = riot_client or RiotAPIClient()

    account = client.get_account_by_riot_id(game_name, tag_line, normalized_platform)
    summoner = client.get_summoner_by_puuid(account.puuid, normalized_platform)
    account_game_name = account.game_name or game_name
    account_tag_line = account.tag_line or tag_line

    jogador_por_puuid = _obter_jogador_por_puuid(db, account.puuid)
    jogador_por_riot_id = obter_jogador_por_riot_id(db, account_game_name, account_tag_line, normalized_platform)

    if jogador_por_puuid is not None and jogador_por_riot_id is not None and jogador_por_puuid.id != jogador_por_riot_id.id:
        _merge_jogador_rows(db, source_id=jogador_por_puuid.id, target_id=jogador_por_riot_id.id)
        jogador = jogador_por_riot_id
    else:
        jogador = jogador_por_riot_id or jogador_por_puuid

    if jogador is None:
        jogador = Jogador(puuid=account.puuid)
        db.add(jogador)

    jogador.puuid = account.puuid
    jogador.game_name = account_game_name
    jogador.tag_line = account_tag_line
    jogador.platform_route = normalized_platform
    jogador.regional_route = regional_route
    jogador.summoner_id = summoner.summoner_id
    jogador.account_id = summoner.account_id
    jogador.profile_icon_id = summoner.profile_icon_id
    jogador.summoner_level = summoner.summoner_level
    if mock_on_loss is not None:
        jogador.mock_on_loss = mock_on_loss
    if discord_user_ids is not None:
        jogador.discord_user_ids = _normalizar_discord_user_ids(discord_user_ids)

    db.commit()
    db.refresh(jogador)
    return jogador


def atualizar_jogador_configuracao(
    db: Session,
    jogador_id: int,
    mock_on_loss: bool | None = None,
    discord_user_ids: list[str] | None = None,
) -> Jogador:
    """
    Updates local settings for one tracked player.

    Parameters:
    ----------
    db : Session
        Active SQLAlchemy database session.
    jogador_id : int
        Primary key of the tracked player.
    mock_on_loss : bool | None
        Optional flag that enables playful Discord alerts when the player loses
        a detected ranked game.
    discord_user_ids : list[str] | None
        Optional full replacement list of Discord user IDs to mention when the
        player loses a detected ranked game.

    Returns:
    -------
    Jogador
        Updated tracked player row.
    """
    jogador = obter_jogador_por_id(db, jogador_id)
    if jogador is None:
        raise ValueError("Jogador não encontrado.")
    if mock_on_loss is not None:
        jogador.mock_on_loss = mock_on_loss
    if discord_user_ids is not None:
        jogador.discord_user_ids = _normalizar_discord_user_ids(discord_user_ids)
    db.commit()
    db.refresh(jogador)
    return jogador


def deletar_jogador(db: Session, jogador_id: int) -> bool:
    """
    Deletes one tracked player and every locally stored row tied to it.

    Parameters:
    ----------
    db : Session
        Active SQLAlchemy database session.
    jogador_id : int
        Primary key of the tracked player to delete.

    Returns:
    -------
    bool
        True when the player existed and was deleted, otherwise False.
    """
    jogador = obter_jogador_por_id(db, jogador_id)
    if jogador is None:
        return False

    partida_ids = list(
        db.execute(
            text("SELECT id FROM partidas WHERE jogador_id = :jogador_id"),
            {"jogador_id": jogador_id},
        ).scalars()
    )
    for partida_id in partida_ids:
        _delete_partida_tree(db, int(partida_id))

    db.execute(
        text("DELETE FROM jogo_ao_vivo_notificacoes WHERE jogador_id = :jogador_id"),
        {"jogador_id": jogador_id},
    )
    db.execute(text("DELETE FROM jogadores WHERE id = :jogador_id"), {"jogador_id": jogador_id})
    db.commit()
    return True


def obter_jogo_atual_jogador(
    db: Session,
    jogador_id: int,
    riot_client: RiotDataProvider | None = None,
) -> CurrentGameSnapshot | None:
    """
    Checks whether one tracked player is currently in an active League game.

    Parameters:
    ----------
    db : Session
        Active SQLAlchemy database session.
    jogador_id : int
        Primary key of the tracked player.
    riot_client : RiotDataProvider | None
        Optional injected Riot data provider for tests or custom configuration.

    Returns:
    -------
    CurrentGameSnapshot | None
        Active game snapshot when the player is in game, otherwise None.
    """
    jogador = obter_jogador_por_id(db, jogador_id)
    if jogador is None:
        raise ValueError("Jogador não encontrado.")
    client = riot_client or RiotAPIClient()
    return client.get_current_game_by_puuid(jogador.puuid, jogador.platform_route)


def _normalizar_discord_user_ids(discord_user_ids: list[str]) -> list[str]:
    """
    Normalizes Discord user IDs for stable storage and mentions.

    Parameters:
    ----------
    discord_user_ids : list[str]
        Raw Discord user IDs, mentions, or numeric strings.

    Returns:
    -------
    list[str]
        Deduplicated numeric Discord user IDs preserving first-seen order.
    """
    normalized_ids = []
    seen_ids = set()
    for raw_user_id in discord_user_ids:
        digits = "".join(character for character in str(raw_user_id or "") if character.isdigit())
        if not digits or digits in seen_ids:
            continue
        normalized_ids.append(digits)
        seen_ids.add(digits)
    return normalized_ids


def _normalizar_riot_id_parte(value: str) -> str:
    """
    Normalizes one Riot ID segment for player lookup comparisons.

    Riot IDs are treated as case-insensitive, and spaces in the game name do
    not change identity. The displayed name stored in the database is preserved
    separately; this helper is only for matching and deduplication.

    Parameters:
    ----------
    value : str
        Riot ID game name or tag line segment.

    Returns:
    -------
    str
        Case-folded value with all whitespace removed.
    """
    return "".join(str(value or "").split()).casefold()


def _obter_jogador_por_puuid(db: Session, puuid: str) -> Jogador | None:
    """
    Retrieves one tracked player by Riot PUUID.

    Parameters:
    ----------
    db : Session
        Active SQLAlchemy database session.
    puuid : str
        Globally unique Riot player identifier.

    Returns:
    -------
    Jogador | None
        Matching tracked player, or None when no record exists.
    """
    statement = select(Jogador).where(Jogador.puuid == puuid)
    return db.scalars(statement).first()


def _merge_jogador_rows(db: Session, source_id: int, target_id: int) -> None:
    """
    Moves related data from one duplicate player row into another.

    Parameters:
    ----------
    db : Session
        Active SQLAlchemy database session.
    source_id : int
        Duplicate player row that will be removed.
    target_id : int
        Player row that will remain.

    Returns:
    -------
    None
        Related rows are moved or removed as a side effect.
    """
    partidas = db.execute(
        text("SELECT id, match_id FROM partidas WHERE jogador_id = :source_id"),
        {"source_id": source_id},
    ).mappings()
    for partida in partidas:
        existing_partida_id = db.execute(
            text(
                """
                SELECT id
                FROM partidas
                WHERE jogador_id = :target_id AND match_id = :match_id
                LIMIT 1
                """
            ),
            {"target_id": target_id, "match_id": partida["match_id"]},
        ).scalar_one_or_none()
        if existing_partida_id is None:
            db.execute(
                text("UPDATE partidas SET jogador_id = :target_id WHERE id = :partida_id"),
                {"target_id": target_id, "partida_id": partida["id"]},
            )
        else:
            _delete_partida_tree(db, partida["id"])

    notificacoes = db.execute(
        text("SELECT id, game_id FROM jogo_ao_vivo_notificacoes WHERE jogador_id = :source_id"),
        {"source_id": source_id},
    ).mappings()
    for notificacao in notificacoes:
        existing_notificacao_id = db.execute(
            text(
                """
                SELECT id
                FROM jogo_ao_vivo_notificacoes
                WHERE jogador_id = :target_id AND game_id = :game_id
                LIMIT 1
                """
            ),
            {"target_id": target_id, "game_id": notificacao["game_id"]},
        ).scalar_one_or_none()
        if existing_notificacao_id is None:
            db.execute(
                text("UPDATE jogo_ao_vivo_notificacoes SET jogador_id = :target_id WHERE id = :notificacao_id"),
                {"target_id": target_id, "notificacao_id": notificacao["id"]},
            )
        else:
            db.execute(
                text("DELETE FROM jogo_ao_vivo_notificacoes WHERE id = :notificacao_id"),
                {"notificacao_id": notificacao["id"]},
            )

    db.execute(text("DELETE FROM jogadores WHERE id = :source_id"), {"source_id": source_id})


def _delete_partida_tree(db: Session, partida_id: int) -> None:
    """
    Deletes one duplicate match and its normalized child rows.

    Parameters:
    ----------
    db : Session
        Active SQLAlchemy database session.
    partida_id : int
        Match row primary key to delete.

    Returns:
    -------
    None
        Child rows and the match row are removed as a side effect.
    """
    for table_name in (
        "partida_timeline_events",
        "partida_timeline_participant_frames",
        "partida_timeline_frames",
        "partida_participantes",
        "partida_times",
    ):
        db.execute(text(f"DELETE FROM {table_name} WHERE partida_id = :partida_id"), {"partida_id": partida_id})
    db.execute(text("DELETE FROM partidas WHERE id = :partida_id"), {"partida_id": partida_id})
