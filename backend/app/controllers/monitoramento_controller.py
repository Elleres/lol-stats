"""HTTP endpoints for live-game monitoring operations."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.monitoramento import (
    MonitoramentoNotificacaoResetResponse,
    MonitoramentoResultadoResponse,
    MonitoramentoStatusResponse,
)
from app.services.monitoramento_service import get_live_game_monitor, resetar_entrega_notificacao_jogador

router = APIRouter(prefix="/monitoramento", tags=["monitoramento"])


@router.get("/status", response_model=MonitoramentoStatusResponse)
def status_monitoramento() -> MonitoramentoStatusResponse:
    """
    Returns the live-game monitor runtime status.

    Parameters:
    ----------
    None

    Returns:
    -------
    MonitoramentoStatusResponse
        Enabled flag, running flag, interval, Discord target count, and last run result.
    """
    return MonitoramentoStatusResponse(**get_live_game_monitor().status())


@router.post("/verificar-agora", response_model=MonitoramentoResultadoResponse)
def verificar_agora() -> MonitoramentoResultadoResponse:
    """
    Runs one live-game monitor pass immediately.

    Parameters:
    ----------
    None

    Returns:
    -------
    MonitoramentoResultadoResponse
        Summary of checked players, in-game detections, notifications, and errors.
    """
    return MonitoramentoResultadoResponse.model_validate(get_live_game_monitor().run_once(), from_attributes=True)


@router.post("/check-now", response_model=MonitoramentoResultadoResponse)
def check_now() -> MonitoramentoResultadoResponse:
    """
    Runs one live-game monitor pass immediately.

    Parameters:
    ----------
    None

    Returns:
    -------
    MonitoramentoResultadoResponse
        Summary of checked players, in-game detections, notifications, and errors.
    """
    return verificar_agora()


@router.delete("/notificacoes/jogador/{jogador_id}", response_model=MonitoramentoNotificacaoResetResponse)
def deletar_notificacao_jogador(
    jogador_id: int,
    game_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> MonitoramentoNotificacaoResetResponse:
    """
    Resets the stored live-game notification for one tracked player.

    Parameters:
    ----------
    jogador_id : int
        Primary key of the tracked player.
    game_id : str | None
        Optional Riot game ID. When absent, the latest notification for the
        player is reset.
    db : Session
        Database session injected by FastAPI.

    Returns:
    -------
    MonitoramentoNotificacaoResetResponse
        Player and game IDs whose delivery state was cleared.
    """
    try:
        reset_result = resetar_entrega_notificacao_jogador(db, jogador_id, game_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    if reset_result.reset_count == 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notificação não encontrada.")
    return MonitoramentoNotificacaoResetResponse.model_validate(reset_result, from_attributes=True)
