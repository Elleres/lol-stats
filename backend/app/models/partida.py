"""ORM mapping for match records collected from Riot Match-V5."""

from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class Partida(Base):
    """Represents one tracked player's perspective in a Riot match."""

    __tablename__ = "partidas"
    __table_args__ = (
        UniqueConstraint("match_id", "jogador_id", name="uq_partidas_match_jogador"),
        Index("ix_partidas_match_id", "match_id"),
        Index("ix_partidas_jogador_created", "jogador_id", "game_creation"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    match_id: Mapped[str] = mapped_column(String(64), nullable=False)
    jogador_id: Mapped[int] = mapped_column(ForeignKey("jogadores.id"), nullable=False)
    queue_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    game_mode: Mapped[str | None] = mapped_column(String(64), nullable=True)
    game_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    game_creation: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    game_duration_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    champion_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    lane: Mapped[str | None] = mapped_column(String(32), nullable=True)
    role: Mapped[str | None] = mapped_column(String(32), nullable=True)
    kills: Mapped[int | None] = mapped_column(Integer, nullable=True)
    deaths: Mapped[int | None] = mapped_column(Integer, nullable=True)
    assists: Mapped[int | None] = mapped_column(Integer, nullable=True)
    win: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    raw_payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    jogador: Mapped["Jogador"] = relationship(back_populates="partidas")

