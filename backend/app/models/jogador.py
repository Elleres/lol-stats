"""ORM mapping for tracked League of Legends players."""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Index, Integer, JSON, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class Jogador(Base):
    """Represents a Riot account/summoner tracked by the local application."""

    __tablename__ = "jogadores"
    __table_args__ = (
        UniqueConstraint("puuid", name="uq_jogadores_puuid"),
        UniqueConstraint("game_name", "tag_line", "platform_route", name="uq_jogadores_riot_id_platform"),
        Index("ix_jogadores_riot_id", "game_name", "tag_line"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    puuid: Mapped[str] = mapped_column(String(128), nullable=False)
    game_name: Mapped[str] = mapped_column(String(64), nullable=False)
    tag_line: Mapped[str] = mapped_column(String(16), nullable=False)
    platform_route: Mapped[str] = mapped_column(String(16), nullable=False, default="br1")
    regional_route: Mapped[str] = mapped_column(String(16), nullable=False, default="americas")
    summoner_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    account_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    profile_icon_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    summoner_level: Mapped[int | None] = mapped_column(Integer, nullable=True)
    mock_on_loss: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="0")
    discord_user_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list, server_default="[]")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    partidas: Mapped[list["Partida"]] = relationship(
        back_populates="jogador",
        cascade="all, delete-orphan",
    )
