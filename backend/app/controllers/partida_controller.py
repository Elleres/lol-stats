"""HTTP endpoints for match ingestion and querying."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.partida import PartidaResponse, PartidaSyncRequest
from app.services.jogador_service import obter_jogador_por_id
from app.services.partida_service import (
    listar_partidas_jogador,
    obter_partida_por_match_id,
    sincronizar_partidas_jogador,
)
from app.services.riot_api import RiotAPIError

router = APIRouter(prefix="/partidas", tags=["partidas"])


@router.get("/{match_id}", response_model=PartidaResponse)
def obter(match_id: str, db: Session = Depends(get_db)) -> PartidaResponse:
    """
    Returns one stored match by Riot match ID.

    Parameters:
    ----------
    match_id : str
        Riot match identifier.
    db : Session
        Database session injected by FastAPI.

    Returns:
    -------
    PartidaResponse
        Serialized stored match record.
    """
    partida = obter_partida_por_match_id(db, match_id)
    if partida is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Partida não encontrada.")
    return partida


@router.get("/jogador/{jogador_id}", response_model=list[PartidaResponse])
def listar_por_jogador(
    jogador_id: int,
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> list[PartidaResponse]:
    """
    Returns stored matches for a tracked player.

    Parameters:
    ----------
    jogador_id : int
        Primary key of the tracked player.
    limit : int
        Maximum number of stored matches to return.
    db : Session
        Database session injected by FastAPI.

    Returns:
    -------
    list[PartidaResponse]
        Serialized stored match records.
    """
    jogador = obter_jogador_por_id(db, jogador_id)
    if jogador is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Jogador não encontrado.")
    return listar_partidas_jogador(db, jogador_id, limit)


@router.post("/sync", response_model=list[PartidaResponse], status_code=status.HTTP_201_CREATED)
def sincronizar(payload: PartidaSyncRequest, db: Session = Depends(get_db)) -> list[PartidaResponse]:
    """
    Collects recent Riot matches for one Riot ID.

    Parameters:
    ----------
    payload : PartidaSyncRequest
        Riot ID, platform route, and number of matches to collect.
    db : Session
        Database session injected by FastAPI.

    Returns:
    -------
    list[PartidaResponse]
        Serialized match records collected or refreshed from Riot API.
    """
    try:
        return sincronizar_partidas_jogador(
            db,
            payload.game_name,
            payload.tag_line,
            payload.platform_route,
            payload.count,
        )
    except RiotAPIError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

