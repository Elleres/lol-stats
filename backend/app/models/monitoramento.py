"""ORM mapping for live-game monitor notifications."""

from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Index, Integer, JSON, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class JogoAoVivoNotificacao(Base):
    """Represents one live-game notification attempt for a tracked player."""

    __tablename__ = "jogo_ao_vivo_notificacoes"
    __table_args__ = (
        UniqueConstraint("jogador_id", "game_id", name="uq_jogo_ao_vivo_jogador_game"),
        Index("ix_jogo_ao_vivo_jogador", "jogador_id"),
        Index("ix_jogo_ao_vivo_game", "game_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    jogador_id: Mapped[int] = mapped_column(ForeignKey("jogadores.id"), nullable=False)
    game_id: Mapped[str] = mapped_column(String(64), nullable=False)
    platform_id: Mapped[str | None] = mapped_column(String(16), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    delivered_targets: Mapped[list[str]] = mapped_column("delivered_webhooks", JSON, nullable=False, default=list)
    failed_targets: Mapped[list[str]] = mapped_column("failed_webhooks", JSON, nullable=False, default=list)
    last_error: Mapped[str | None] = mapped_column(String(512), nullable=True)
    raw_payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    loss_mock_status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending", server_default="pending")
    loss_mock_check_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    loss_mock_last_error: Mapped[str | None] = mapped_column(String(512), nullable=True)
    loss_mock_payload: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    detected_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
    notified_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    loss_mock_checked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    loss_mock_notified_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    jogador: Mapped["Jogador"] = relationship()
