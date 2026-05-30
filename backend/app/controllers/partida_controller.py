"""HTTP endpoints for match ingestion and querying."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.partida import (
    PartidaDetalheResponse,
    PartidaResponse,
    PartidaSyncRequest,
    PartidaTimelineResponse,
)
from app.services.jogador_service import obter_jogador_por_id
from app.services.partida_service import (
    carregar_partidas_antigas_jogador,
    listar_partidas_jogador,
    obter_detalhes_partida_por_match_id,
    obter_partida_por_match_id,
    obter_timeline_partida_por_match_id,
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


@router.get("/{match_id}/detalhes", response_model=PartidaDetalheResponse)
def obter_detalhes(match_id: str, db: Session = Depends(get_db)) -> PartidaDetalheResponse:
    """
    Returns one stored match with participant and team detail rows.

    Parameters:
    ----------
    match_id : str
        Riot match identifier.
    db : Session
        Database session injected by FastAPI.

    Returns:
    -------
    PartidaDetalheResponse
        Serialized match record with normalized participant and team details.
    """
    partida = obter_detalhes_partida_por_match_id(db, match_id)
    if partida is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Partida não encontrada.")
    return partida


@router.get("/{match_id}/timeline", response_model=PartidaTimelineResponse)
def obter_timeline(match_id: str, db: Session = Depends(get_db)) -> PartidaTimelineResponse:
    """
    Returns one stored match timeline with frames, participant snapshots, and events.

    Parameters:
    ----------
    match_id : str
        Riot match identifier.
    db : Session
        Database session injected by FastAPI.

    Returns:
    -------
    PartidaTimelineResponse
        Serialized timeline frames, participant snapshots, and events.
    """
    partida = obter_timeline_partida_por_match_id(db, match_id)
    if partida is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Partida não encontrada.")
    return PartidaTimelineResponse(match_id=partida.match_id, frames=partida.timeline_frames)


@router.get("/jogador/{jogador_id}", response_model=list[PartidaResponse])
def listar_por_jogador(
    jogador_id: int,
    limit: int = Query(default=10, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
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
    offset : int
        Number of ordered match records to skip before returning results.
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
    return listar_partidas_jogador(db, jogador_id, limit, offset)


@router.post(
    "/jogador/{jogador_id}/carregar-mais",
    response_model=list[PartidaResponse],
    status_code=status.HTTP_201_CREATED,
)
def carregar_mais(jogador_id: int, db: Session = Depends(get_db)) -> list[PartidaResponse]:
    """
    Collects the next older page of stored matches for one tracked player.

    Parameters:
    ----------
    jogador_id : int
        Primary key of the tracked player.
    db : Session
        Database session injected by FastAPI.

    Returns:
    -------
    list[PartidaResponse]
        Serialized older match records collected from Riot API.
    """
    jogador = obter_jogador_por_id(db, jogador_id)
    if jogador is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Jogador não encontrado.")
    try:
        return carregar_partidas_antigas_jogador(db, jogador_id, limit=10, include_timeline=True)
    except RiotAPIError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/sync", response_model=list[PartidaResponse], status_code=status.HTTP_201_CREATED)
def sincronizar(payload: PartidaSyncRequest, db: Session = Depends(get_db)) -> list[PartidaResponse]:
    """
    Collects new Riot matches for one Riot ID.

    Parameters:
    ----------
    payload : PartidaSyncRequest
        Riot ID and platform route to synchronize.
    db : Session
        Database session injected by FastAPI.

    Returns:
    -------
    list[PartidaResponse]
        Serialized match records collected or refreshed from Riot API.
    """
    try:
        return sincronizar_partidas_jogador(
            db=db,
            game_name=payload.game_name,
            tag_line=payload.tag_line,
            platform_route=payload.platform_route,
            count=10,
            include_timeline=True,
        )
    except RiotAPIError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
