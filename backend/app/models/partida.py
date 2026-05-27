"""ORM mapping for match records collected from Riot Match-V5."""

from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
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
    data_version: Mapped[str | None] = mapped_column(String(16), nullable=True)
    platform_id: Mapped[str | None] = mapped_column(String(16), nullable=True)
    game_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    game_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    game_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    map_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    queue_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    game_mode: Mapped[str | None] = mapped_column(String(64), nullable=True)
    game_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    game_creation: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    game_start_timestamp: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    game_end_timestamp: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    game_duration_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    end_of_game_result: Mapped[str | None] = mapped_column(String(64), nullable=True)
    tournament_code: Mapped[str | None] = mapped_column(String(128), nullable=True)
    champion_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    champion_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    champion_level: Mapped[int | None] = mapped_column(Integer, nullable=True)
    team_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    team_position: Mapped[str | None] = mapped_column(String(32), nullable=True)
    individual_position: Mapped[str | None] = mapped_column(String(32), nullable=True)
    lane: Mapped[str | None] = mapped_column(String(32), nullable=True)
    role: Mapped[str | None] = mapped_column(String(32), nullable=True)
    kills: Mapped[int | None] = mapped_column(Integer, nullable=True)
    deaths: Mapped[int | None] = mapped_column(Integer, nullable=True)
    assists: Mapped[int | None] = mapped_column(Integer, nullable=True)
    win: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    total_minions_killed: Mapped[int | None] = mapped_column(Integer, nullable=True)
    neutral_minions_killed: Mapped[int | None] = mapped_column(Integer, nullable=True)
    gold_earned: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_damage_dealt_to_champions: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_damage_taken: Mapped[int | None] = mapped_column(Integer, nullable=True)
    vision_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    wards_placed: Mapped[int | None] = mapped_column(Integer, nullable=True)
    wards_killed: Mapped[int | None] = mapped_column(Integer, nullable=True)
    item0: Mapped[int | None] = mapped_column(Integer, nullable=True)
    item1: Mapped[int | None] = mapped_column(Integer, nullable=True)
    item2: Mapped[int | None] = mapped_column(Integer, nullable=True)
    item3: Mapped[int | None] = mapped_column(Integer, nullable=True)
    item4: Mapped[int | None] = mapped_column(Integer, nullable=True)
    item5: Mapped[int | None] = mapped_column(Integer, nullable=True)
    item6: Mapped[int | None] = mapped_column(Integer, nullable=True)
    raw_payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    jogador: Mapped["Jogador"] = relationship(back_populates="partidas")
    participantes: Mapped[list["PartidaParticipante"]] = relationship(
        back_populates="partida",
        cascade="all, delete-orphan",
        order_by="PartidaParticipante.participant_id",
    )
    times: Mapped[list["PartidaTime"]] = relationship(
        back_populates="partida",
        cascade="all, delete-orphan",
        order_by="PartidaTime.team_id",
    )
    timeline_frames: Mapped[list["PartidaTimelineFrame"]] = relationship(
        back_populates="partida",
        cascade="all, delete-orphan",
        order_by="PartidaTimelineFrame.frame_index",
    )
    timeline_events: Mapped[list["PartidaTimelineEvent"]] = relationship(
        back_populates="partida",
        cascade="all, delete-orphan",
        order_by="PartidaTimelineEvent.event_index",
    )


class PartidaParticipante(Base):
    """Represents one participant row from a Riot Match-V5 payload."""

    __tablename__ = "partida_participantes"
    __table_args__ = (
        UniqueConstraint("partida_id", "participant_id", name="uq_participantes_partida_participant"),
        Index("ix_participantes_partida", "partida_id"),
        Index("ix_participantes_puuid", "puuid"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    partida_id: Mapped[int] = mapped_column(ForeignKey("partidas.id"), nullable=False)
    participant_id: Mapped[int] = mapped_column(Integer, nullable=False)
    puuid: Mapped[str | None] = mapped_column(String(128), nullable=True)
    riot_id_game_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    riot_id_tagline: Mapped[str | None] = mapped_column(String(16), nullable=True)
    summoner_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    summoner_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    team_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    team_position: Mapped[str | None] = mapped_column(String(32), nullable=True)
    individual_position: Mapped[str | None] = mapped_column(String(32), nullable=True)
    lane: Mapped[str | None] = mapped_column(String(32), nullable=True)
    role: Mapped[str | None] = mapped_column(String(32), nullable=True)
    champion_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    champion_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    champion_level: Mapped[int | None] = mapped_column(Integer, nullable=True)
    summoner1_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    summoner2_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    item0: Mapped[int | None] = mapped_column(Integer, nullable=True)
    item1: Mapped[int | None] = mapped_column(Integer, nullable=True)
    item2: Mapped[int | None] = mapped_column(Integer, nullable=True)
    item3: Mapped[int | None] = mapped_column(Integer, nullable=True)
    item4: Mapped[int | None] = mapped_column(Integer, nullable=True)
    item5: Mapped[int | None] = mapped_column(Integer, nullable=True)
    item6: Mapped[int | None] = mapped_column(Integer, nullable=True)
    kills: Mapped[int | None] = mapped_column(Integer, nullable=True)
    deaths: Mapped[int | None] = mapped_column(Integer, nullable=True)
    assists: Mapped[int | None] = mapped_column(Integer, nullable=True)
    win: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    total_minions_killed: Mapped[int | None] = mapped_column(Integer, nullable=True)
    neutral_minions_killed: Mapped[int | None] = mapped_column(Integer, nullable=True)
    gold_earned: Mapped[int | None] = mapped_column(Integer, nullable=True)
    gold_spent: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_damage_dealt: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_damage_dealt_to_champions: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_damage_taken: Mapped[int | None] = mapped_column(Integer, nullable=True)
    damage_dealt_to_objectives: Mapped[int | None] = mapped_column(Integer, nullable=True)
    damage_dealt_to_turrets: Mapped[int | None] = mapped_column(Integer, nullable=True)
    damage_self_mitigated: Mapped[int | None] = mapped_column(Integer, nullable=True)
    magic_damage_dealt_to_champions: Mapped[int | None] = mapped_column(Integer, nullable=True)
    physical_damage_dealt_to_champions: Mapped[int | None] = mapped_column(Integer, nullable=True)
    true_damage_dealt_to_champions: Mapped[int | None] = mapped_column(Integer, nullable=True)
    vision_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    wards_placed: Mapped[int | None] = mapped_column(Integer, nullable=True)
    wards_killed: Mapped[int | None] = mapped_column(Integer, nullable=True)
    detector_wards_placed: Mapped[int | None] = mapped_column(Integer, nullable=True)
    first_blood_kill: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    first_blood_assist: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    first_tower_kill: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    first_tower_assist: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    double_kills: Mapped[int | None] = mapped_column(Integer, nullable=True)
    triple_kills: Mapped[int | None] = mapped_column(Integer, nullable=True)
    quadra_kills: Mapped[int | None] = mapped_column(Integer, nullable=True)
    penta_kills: Mapped[int | None] = mapped_column(Integer, nullable=True)
    largest_multi_kill: Mapped[int | None] = mapped_column(Integer, nullable=True)
    turret_kills: Mapped[int | None] = mapped_column(Integer, nullable=True)
    inhibitor_kills: Mapped[int | None] = mapped_column(Integer, nullable=True)
    objectives_stolen: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_heal: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_heals_on_teammates: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_time_cc_dealt: Mapped[int | None] = mapped_column(Integer, nullable=True)
    time_played: Mapped[int | None] = mapped_column(Integer, nullable=True)
    spell1_casts: Mapped[int | None] = mapped_column(Integer, nullable=True)
    spell2_casts: Mapped[int | None] = mapped_column(Integer, nullable=True)
    spell3_casts: Mapped[int | None] = mapped_column(Integer, nullable=True)
    spell4_casts: Mapped[int | None] = mapped_column(Integer, nullable=True)
    perks: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    challenges: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    missions: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    raw_payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    partida: Mapped["Partida"] = relationship(back_populates="participantes")


class PartidaTime(Base):
    """Represents one team row and objective summary from a Riot Match-V5 payload."""

    __tablename__ = "partida_times"
    __table_args__ = (
        UniqueConstraint("partida_id", "team_id", name="uq_times_partida_team"),
        Index("ix_times_partida", "partida_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    partida_id: Mapped[int] = mapped_column(ForeignKey("partidas.id"), nullable=False)
    team_id: Mapped[int] = mapped_column(Integer, nullable=False)
    win: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    baron_first: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    baron_kills: Mapped[int | None] = mapped_column(Integer, nullable=True)
    champion_first: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    champion_kills: Mapped[int | None] = mapped_column(Integer, nullable=True)
    dragon_first: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    dragon_kills: Mapped[int | None] = mapped_column(Integer, nullable=True)
    horde_first: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    horde_kills: Mapped[int | None] = mapped_column(Integer, nullable=True)
    inhibitor_first: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    inhibitor_kills: Mapped[int | None] = mapped_column(Integer, nullable=True)
    rift_herald_first: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    rift_herald_kills: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tower_first: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    tower_kills: Mapped[int | None] = mapped_column(Integer, nullable=True)
    bans: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON, nullable=True)
    objectives: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    raw_payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    partida: Mapped["Partida"] = relationship(back_populates="times")


class PartidaTimelineFrame(Base):
    """Represents one time frame from a Riot Match-V5 timeline payload."""

    __tablename__ = "partida_timeline_frames"
    __table_args__ = (
        UniqueConstraint("partida_id", "frame_index", name="uq_timeline_frames_partida_index"),
        Index("ix_timeline_frames_partida", "partida_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    partida_id: Mapped[int] = mapped_column(ForeignKey("partidas.id"), nullable=False)
    frame_index: Mapped[int] = mapped_column(Integer, nullable=False)
    timestamp: Mapped[int | None] = mapped_column(Integer, nullable=True)
    raw_payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    partida: Mapped["Partida"] = relationship(back_populates="timeline_frames")
    participant_frames: Mapped[list["PartidaTimelineParticipantFrame"]] = relationship(
        back_populates="frame",
        cascade="all, delete-orphan",
        order_by="PartidaTimelineParticipantFrame.participant_id",
    )
    events: Mapped[list["PartidaTimelineEvent"]] = relationship(
        back_populates="frame",
        cascade="all, delete-orphan",
        order_by="PartidaTimelineEvent.event_index",
    )


class PartidaTimelineParticipantFrame(Base):
    """Represents one participant snapshot inside a timeline frame."""

    __tablename__ = "partida_timeline_participant_frames"
    __table_args__ = (
        UniqueConstraint("frame_id", "participant_id", name="uq_timeline_participant_frame"),
        Index("ix_timeline_participant_frames_partida", "partida_id"),
        Index("ix_timeline_participant_frames_participant", "partida_id", "participant_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    partida_id: Mapped[int] = mapped_column(ForeignKey("partidas.id"), nullable=False)
    frame_id: Mapped[int] = mapped_column(ForeignKey("partida_timeline_frames.id"), nullable=False)
    frame_index: Mapped[int] = mapped_column(Integer, nullable=False)
    participant_id: Mapped[int] = mapped_column(Integer, nullable=False)
    timestamp: Mapped[int | None] = mapped_column(Integer, nullable=True)
    current_gold: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_gold: Mapped[int | None] = mapped_column(Integer, nullable=True)
    level: Mapped[int | None] = mapped_column(Integer, nullable=True)
    xp: Mapped[int | None] = mapped_column(Integer, nullable=True)
    minions_killed: Mapped[int | None] = mapped_column(Integer, nullable=True)
    jungle_minions_killed: Mapped[int | None] = mapped_column(Integer, nullable=True)
    position: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    damage_stats: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    raw_payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    frame: Mapped["PartidaTimelineFrame"] = relationship(back_populates="participant_frames")


class PartidaTimelineEvent(Base):
    """Represents one event row from a Riot Match-V5 timeline payload."""

    __tablename__ = "partida_timeline_events"
    __table_args__ = (
        UniqueConstraint("partida_id", "event_index", name="uq_timeline_events_partida_index"),
        Index("ix_timeline_events_partida", "partida_id"),
        Index("ix_timeline_events_type", "partida_id", "event_type"),
        Index("ix_timeline_events_timestamp", "partida_id", "timestamp"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    partida_id: Mapped[int] = mapped_column(ForeignKey("partidas.id"), nullable=False)
    frame_id: Mapped[int] = mapped_column(ForeignKey("partida_timeline_frames.id"), nullable=False)
    frame_index: Mapped[int] = mapped_column(Integer, nullable=False)
    event_index: Mapped[int] = mapped_column(Integer, nullable=False)
    timestamp: Mapped[int | None] = mapped_column(Integer, nullable=True)
    real_timestamp: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    event_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    participant_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    creator_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    killer_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    victim_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    assisting_participant_ids: Mapped[list[int] | None] = mapped_column(JSON, nullable=True)
    team_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    item_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    before_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    after_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    skill_slot: Mapped[int | None] = mapped_column(Integer, nullable=True)
    level_up_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    level: Mapped[int | None] = mapped_column(Integer, nullable=True)
    monster_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    monster_sub_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    building_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    tower_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    lane_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ward_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    kill_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    winning_team: Mapped[int | None] = mapped_column(Integer, nullable=True)
    position: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    raw_payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    partida: Mapped["Partida"] = relationship(back_populates="timeline_events")
    frame: Mapped["PartidaTimelineFrame"] = relationship(back_populates="events")
