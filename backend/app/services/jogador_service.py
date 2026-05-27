"""Business rules for player lookup and persistence."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.jogador import Jogador
from app.services.riot_api import RiotAPIClient, regional_route_for_platform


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


def obter_jogador_por_riot_id(db: Session, game_name: str, tag_line: str) -> Jogador | None:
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

    Returns:
    -------
    Jogador | None
        Matching tracked player, or None when no record exists.
    """
    statement = select(Jogador).where(
        Jogador.game_name == game_name,
        Jogador.tag_line == tag_line,
    )
    return db.scalars(statement).first()


def sincronizar_jogador(
    db: Session,
    game_name: str,
    tag_line: str,
    platform_route: str,
    riot_client: RiotAPIClient | None = None,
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
    riot_client : RiotAPIClient | None
        Optional injected Riot API client for tests or custom configuration.

    Returns:
    -------
    Jogador
        Persisted tracked player refreshed with the latest Riot metadata.
    """
    normalized_platform = platform_route.lower()
    regional_route = regional_route_for_platform(normalized_platform)
    client = riot_client or RiotAPIClient()

    account = client.get_account_by_riot_id(game_name, tag_line, regional_route)
    summoner = client.get_summoner_by_puuid(account["puuid"], normalized_platform)

    jogador = _obter_jogador_por_puuid(db, account["puuid"])
    if jogador is None:
        jogador = Jogador(puuid=account["puuid"])
        db.add(jogador)

    jogador.game_name = account.get("gameName", game_name)
    jogador.tag_line = account.get("tagLine", tag_line)
    jogador.platform_route = normalized_platform
    jogador.regional_route = regional_route
    jogador.summoner_id = summoner.get("id")
    jogador.account_id = summoner.get("accountId")
    jogador.profile_icon_id = summoner.get("profileIconId")
    jogador.summoner_level = summoner.get("summonerLevel")

    db.commit()
    db.refresh(jogador)
    return jogador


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

