"""HTTP endpoints for tracked player operations."""

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.jogador import (
    JogoAtualResponse,
    JogadorResponse,
    JogadorResumoResponse,
    JogadorSyncRequest,
    JogadorUpdateRequest,
)
from app.services.jogador_service import (
    atualizar_jogador_configuracao,
    deletar_jogador,
    listar_jogadores,
    obter_jogador_por_id,
    obter_jogo_atual_jogador,
    sincronizar_jogador,
)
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


@router.patch("/{jogador_id}", response_model=JogadorResponse)
def atualizar(jogador_id: int, payload: JogadorUpdateRequest, db: Session = Depends(get_db)) -> JogadorResponse:
    """
    Updates local settings for one tracked player.

    Parameters:
    ----------
    jogador_id : int
        Primary key of the tracked player.
    payload : JogadorUpdateRequest
        Local player settings to update.
    db : Session
        Database session injected by FastAPI.

    Returns:
    -------
    JogadorResponse
        Serialized tracked player after the update.
    """
    try:
        return atualizar_jogador_configuracao(
            db,
            jogador_id,
            mock_on_loss=payload.mock_on_loss,
            discord_user_ids=payload.discord_user_ids,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.delete("/{jogador_id}", status_code=status.HTTP_204_NO_CONTENT)
def deletar(jogador_id: int, db: Session = Depends(get_db)) -> Response:
    """
    Deletes one tracked player and all local data tied to it.

    Parameters:
    ----------
    jogador_id : int
        Primary key of the tracked player.
    db : Session
        Database session injected by FastAPI.

    Returns:
    -------
    Response
        Empty 204 response when the player was deleted.
    """
    if not deletar_jogador(db, jogador_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Jogador não encontrado.")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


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


@router.get("/{jogador_id}/jogo-atual", response_model=JogoAtualResponse)
def jogo_atual(jogador_id: int, db: Session = Depends(get_db)) -> JogoAtualResponse:
    """
    Checks whether one tracked player is currently in an active League game.

    Parameters:
    ----------
    jogador_id : int
        Primary key of the tracked player.
    db : Session
        Database session injected by FastAPI.

    Returns:
    -------
    JogoAtualResponse
        Active-game status and game data when the player is currently in game.
    """
    jogador = obter_jogador_por_id(db, jogador_id)
    if jogador is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Jogador não encontrado.")
    try:
        current_game = obter_jogo_atual_jogador(db, jogador_id)
    except RiotAPIError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    if current_game is None:
        return JogoAtualResponse(jogador=jogador, in_game=False)

    return JogoAtualResponse(
        jogador=jogador,
        in_game=True,
        game_id=current_game.game_id,
        platform_id=current_game.platform_id,
        game_mode=current_game.game_mode,
        game_type=current_game.game_type,
        map_id=current_game.map_id,
        queue_id=current_game.queue_id,
        game_start_timestamp_ms=current_game.game_start_timestamp_ms,
        game_length_seconds=current_game.game_length_seconds,
        participants=[participant.to_storage() for participant in current_game.participants],
    )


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
        return sincronizar_jogador(
            db,
            payload.game_name,
            payload.tag_line,
            payload.platform_route,
            mock_on_loss=payload.mock_on_loss,
            discord_user_ids=payload.discord_user_ids,
        )
    except RiotAPIError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
