"""HTTP endpoints for tracked player operations."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.jogador import JogadorResponse, JogadorResumoResponse, JogadorSyncRequest
from app.services.jogador_service import listar_jogadores, obter_jogador_por_id, sincronizar_jogador
from app.services.partida_service import calcular_estatisticas_jogador
from app.services.riot_api import RiotAPIError

router = APIRouter(prefix="/jogadores", tags=["jogadores"])


@router.get("", response_model=list[JogadorResponse])
def listar(db: Session = Depends(get_db)) -> list[JogadorResponse]:
    """
    Returns all players currently tracked in the local database.

    Parameters:
    ----------
    db : Session
        Database session injected by FastAPI.

    Returns:
    -------
    list[JogadorResponse]
        Serialized collection of tracked players.
    """
    return listar_jogadores(db)


@router.get("/{jogador_id}", response_model=JogadorResponse)
def obter(jogador_id: int, db: Session = Depends(get_db)) -> JogadorResponse:
    """
    Returns one tracked player by local database ID.

    Parameters:
    ----------
    jogador_id : int
        Primary key of the tracked player.
    db : Session
        Database session injected by FastAPI.

    Returns:
    -------
    JogadorResponse
        Serialized tracked player.
    """
    jogador = obter_jogador_por_id(db, jogador_id)
    if jogador is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Jogador não encontrado.")
    return jogador


@router.get("/{jogador_id}/resumo", response_model=JogadorResumoResponse)
def resumo(jogador_id: int, db: Session = Depends(get_db)) -> JogadorResumoResponse:
    """
    Returns aggregate local statistics for one tracked player.

    Parameters:
    ----------
    jogador_id : int
        Primary key of the tracked player.
    db : Session
        Database session injected by FastAPI.

    Returns:
    -------
    JogadorResumoResponse
        Player data plus aggregate statistics computed from stored matches.
    """
    jogador = obter_jogador_por_id(db, jogador_id)
    if jogador is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Jogador não encontrado.")
    estatisticas = calcular_estatisticas_jogador(db, jogador)
    return JogadorResumoResponse(jogador=jogador, **estatisticas)


@router.post("/sync", response_model=JogadorResponse, status_code=status.HTTP_201_CREATED)
def sincronizar(payload: JogadorSyncRequest, db: Session = Depends(get_db)) -> JogadorResponse:
    """
    Fetches Riot account metadata and creates or updates a tracked player.

    Parameters:
    ----------
    payload : JogadorSyncRequest
        Riot ID and platform route to synchronize.
    db : Session
        Database session injected by FastAPI.

    Returns:
    -------
    JogadorResponse
        Serialized tracked player after synchronization.
    """
    try:
        return sincronizar_jogador(db, payload.game_name, payload.tag_line, payload.platform_route)
    except RiotAPIError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

