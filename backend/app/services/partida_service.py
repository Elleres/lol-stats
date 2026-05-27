"""Business rules for match ingestion, querying, and basic statistics."""

from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.jogador import Jogador
from app.models.partida import Partida
from app.services.jogador_service import sincronizar_jogador
from app.services.riot_api import RiotAPIClient


def sincronizar_partidas_jogador(
    db: Session,
    game_name: str,
    tag_line: str,
    platform_route: str,
    count: int = 10,
    riot_client: RiotAPIClient | None = None,
) -> list[Partida]:
    """
    Collects recent matches for one Riot ID and stores participant statistics.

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
    count : int
        Number of recent match IDs to request from Riot API.
    riot_client : RiotAPIClient | None
        Optional injected Riot API client for tests or custom configuration.

    Returns:
    -------
    list[Partida]
        Persisted match records from the tracked player's perspective.
    """
    client = riot_client or RiotAPIClient()
    jogador = sincronizar_jogador(db, game_name, tag_line, platform_route, client)
    match_ids = client.get_match_ids_by_puuid(jogador.puuid, jogador.regional_route, count=count)
    partidas = []

    for match_id in match_ids:
        payload = client.get_match(match_id, jogador.regional_route)
        partidas.append(_upsert_partida(db, jogador, payload))

    db.commit()
    for partida in partidas:
        db.refresh(partida)
    return partidas


def listar_partidas_jogador(db: Session, jogador_id: int, limit: int = 20) -> list[Partida]:
    """
    Lists stored matches for one tracked player.

    Parameters:
    ----------
    db : Session
        Active SQLAlchemy database session.
    jogador_id : int
        Primary key of the tracked player.
    limit : int
        Maximum number of stored matches to return.

    Returns:
    -------
    list[Partida]
        Stored match records ordered from newest to oldest.
    """
    statement = (
        select(Partida)
        .where(Partida.jogador_id == jogador_id)
        .order_by(Partida.game_creation.desc(), Partida.created_at.desc())
        .limit(limit)
    )
    return list(db.scalars(statement).all())


def obter_partida_por_match_id(db: Session, match_id: str) -> Partida | None:
    """
    Retrieves one stored match by Riot match ID.

    Parameters:
    ----------
    db : Session
        Active SQLAlchemy database session.
    match_id : str
        Riot match identifier.

    Returns:
    -------
    Partida | None
        Matching match record, or None when no record exists.
    """
    statement = select(Partida).where(Partida.match_id == match_id)
    return db.scalars(statement).first()


def calcular_estatisticas_jogador(db: Session, jogador: Jogador) -> dict[str, float | int]:
    """
    Computes simple aggregate statistics from locally stored matches.

    Parameters:
    ----------
    db : Session
        Active SQLAlchemy database session.
    jogador : Jogador
        Tracked player whose local match records will be summarized.

    Returns:
    -------
    dict[str, float | int]
        Totals, win rate, and average KDA components for the tracked player.
    """
    partidas = listar_partidas_jogador(db, jogador.id, limit=500)
    total = len(partidas)
    vitorias = sum(1 for partida in partidas if partida.win is True)
    derrotas = sum(1 for partida in partidas if partida.win is False)
    kills = sum(partida.kills or 0 for partida in partidas)
    deaths = sum(partida.deaths or 0 for partida in partidas)
    assists = sum(partida.assists or 0 for partida in partidas)

    return {
        "total_partidas": total,
        "vitorias": vitorias,
        "derrotas": derrotas,
        "win_rate": round((vitorias / total) * 100, 2) if total else 0.0,
        "media_kills": round(kills / total, 2) if total else 0.0,
        "media_deaths": round(deaths / total, 2) if total else 0.0,
        "media_assists": round(assists / total, 2) if total else 0.0,
    }


def _upsert_partida(db: Session, jogador: Jogador, payload: dict[str, Any]) -> Partida:
    """
    Creates or updates a local match record from a Riot Match-V5 payload.

    Parameters:
    ----------
    db : Session
        Active SQLAlchemy database session.
    jogador : Jogador
        Tracked player associated with the match.
    payload : dict[str, Any]
        Full Match-V5 payload returned by Riot API.

    Returns:
    -------
    Partida
        Persisted match record from the tracked player's perspective.
    """
    match_id = payload["metadata"]["matchId"]
    participant = _extrair_participante(payload, jogador.puuid)
    info = payload.get("info", {})
    statement = select(Partida).where(
        Partida.match_id == match_id,
        Partida.jogador_id == jogador.id,
    )
    partida = db.scalars(statement).first()

    if partida is None:
        partida = Partida(match_id=match_id, jogador_id=jogador.id, raw_payload=payload)
        db.add(partida)

    partida.queue_id = info.get("queueId")
    partida.game_mode = info.get("gameMode")
    partida.game_type = info.get("gameType")
    partida.game_creation = _datetime_from_millis(info.get("gameCreation"))
    partida.game_duration_seconds = info.get("gameDuration")
    partida.champion_name = participant.get("championName")
    partida.lane = participant.get("lane")
    partida.role = participant.get("role")
    partida.kills = participant.get("kills")
    partida.deaths = participant.get("deaths")
    partida.assists = participant.get("assists")
    partida.win = participant.get("win")
    partida.raw_payload = payload
    return partida


def _extrair_participante(payload: dict[str, Any], puuid: str) -> dict[str, Any]:
    """
    Extracts the tracked participant from a full Match-V5 payload.

    Parameters:
    ----------
    payload : dict[str, Any]
        Full Match-V5 payload returned by Riot API.
    puuid : str
        Globally unique Riot player identifier.

    Returns:
    -------
    dict[str, Any]
        Participant payload corresponding to the supplied PUUID.
    """
    participants = payload.get("info", {}).get("participants", [])
    for participant in participants:
        if participant.get("puuid") == puuid:
            return participant
    raise ValueError("Tracked player PUUID was not present in Riot match payload.")


def _datetime_from_millis(value: int | None) -> datetime | None:
    """
    Converts Riot epoch milliseconds to a UTC datetime.

    Parameters:
    ----------
    value : int | None
        Epoch milliseconds returned by Riot API.

    Returns:
    -------
    datetime | None
        UTC datetime when a value is provided, otherwise None.
    """
    if value is None:
        return None
    return datetime.utcfromtimestamp(value / 1000)
