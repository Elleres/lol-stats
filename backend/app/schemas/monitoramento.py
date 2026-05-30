"""DTOs for live-game monitor API responses."""

from datetime import datetime

from pydantic import BaseModel, Field


class MonitoramentoResultadoResponse(BaseModel):
    """Response payload describing one monitor cycle result."""

    checked_players: int = 0
    in_game_players: int = 0
    notifications_sent: int = 0
    notifications_skipped: int = 0
    loss_mock_notifications_sent: int = 0
    loss_mock_notifications_skipped: int = 0
    errors: list[str] = Field(default_factory=list)


class MonitoramentoStatusResponse(BaseModel):
    """Response payload describing live-game monitor runtime state."""

    enabled: bool
    running: bool
    interval_seconds: int
    notification_target_count: int
    last_run_at: datetime | None = None
    last_result: MonitoramentoResultadoResponse | None = None


class MonitoramentoNotificacaoResetResponse(BaseModel):
    """Response payload for a reset live-game notification delivery."""

    jogador_id: int
    riot_id: str
    game_ids: list[str] = Field(default_factory=list)
    reset_count: int = 0
