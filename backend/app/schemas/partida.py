"""DTOs for match-related API requests and responses."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class PartidaSyncRequest(BaseModel):
    """Input payload for collecting recent matches for one Riot ID."""

    game_name: str = Field(..., min_length=3, max_length=16, examples=["Faker"])
    tag_line: str = Field(..., min_length=3, max_length=5, examples=["KR1"])
    platform_route: str = Field(default="br1", min_length=2, max_length=8, examples=["br1"])
    count: int = Field(default=10, ge=1, le=100)
    include_timeline: bool = Field(default=True)


class PartidaResponse(BaseModel):
    """Response payload describing one collected match from the tracked player's view."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    match_id: str
    jogador_id: int
    data_version: str | None = None
    platform_id: str | None = None
    game_id: int | None = None
    game_name: str | None = None
    game_version: str | None = None
    map_id: int | None = None
    queue_id: int | None = None
    game_mode: str | None = None
    game_type: str | None = None
    game_creation: datetime | None = None
    game_start_timestamp: datetime | None = None
    game_end_timestamp: datetime | None = None
    game_duration_seconds: int | None = None
    end_of_game_result: str | None = None
    tournament_code: str | None = None
    champion_name: str | None = None
    champion_id: int | None = None
    champion_level: int | None = None
    team_id: int | None = None
    team_position: str | None = None
    individual_position: str | None = None
    lane: str | None = None
    role: str | None = None
    kills: int | None = None
    deaths: int | None = None
    assists: int | None = None
    win: bool | None = None
    total_minions_killed: int | None = None
    neutral_minions_killed: int | None = None
    gold_earned: int | None = None
    total_damage_dealt_to_champions: int | None = None
    total_damage_taken: int | None = None
    vision_score: int | None = None
    wards_placed: int | None = None
    wards_killed: int | None = None
    item0: int | None = None
    item1: int | None = None
    item2: int | None = None
    item3: int | None = None
    item4: int | None = None
    item5: int | None = None
    item6: int | None = None
    created_at: datetime
    updated_at: datetime


class PartidaParticipanteResponse(BaseModel):
    """Response payload describing one participant in a stored match."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    partida_id: int
    participant_id: int
    puuid: str | None = None
    riot_id_game_name: str | None = None
    riot_id_tagline: str | None = None
    summoner_name: str | None = None
    summoner_id: str | None = None
    team_id: int | None = None
    team_position: str | None = None
    individual_position: str | None = None
    lane: str | None = None
    role: str | None = None
    champion_id: int | None = None
    champion_name: str | None = None
    champion_level: int | None = None
    summoner1_id: int | None = None
    summoner2_id: int | None = None
    item0: int | None = None
    item1: int | None = None
    item2: int | None = None
    item3: int | None = None
    item4: int | None = None
    item5: int | None = None
    item6: int | None = None
    kills: int | None = None
    deaths: int | None = None
    assists: int | None = None
    win: bool | None = None
    total_minions_killed: int | None = None
    neutral_minions_killed: int | None = None
    gold_earned: int | None = None
    gold_spent: int | None = None
    total_damage_dealt: int | None = None
    total_damage_dealt_to_champions: int | None = None
    total_damage_taken: int | None = None
    damage_dealt_to_objectives: int | None = None
    damage_dealt_to_turrets: int | None = None
    damage_self_mitigated: int | None = None
    magic_damage_dealt_to_champions: int | None = None
    physical_damage_dealt_to_champions: int | None = None
    true_damage_dealt_to_champions: int | None = None
    vision_score: int | None = None
    wards_placed: int | None = None
    wards_killed: int | None = None
    detector_wards_placed: int | None = None
    first_blood_kill: bool | None = None
    first_blood_assist: bool | None = None
    first_tower_kill: bool | None = None
    first_tower_assist: bool | None = None
    double_kills: int | None = None
    triple_kills: int | None = None
    quadra_kills: int | None = None
    penta_kills: int | None = None
    largest_multi_kill: int | None = None
    turret_kills: int | None = None
    inhibitor_kills: int | None = None
    objectives_stolen: int | None = None
    total_heal: int | None = None
    total_heals_on_teammates: int | None = None
    total_time_cc_dealt: int | None = None
    time_played: int | None = None
    spell1_casts: int | None = None
    spell2_casts: int | None = None
    spell3_casts: int | None = None
    spell4_casts: int | None = None
    perks: dict[str, Any] | None = None
    challenges: dict[str, Any] | None = None
    missions: dict[str, Any] | None = None
    created_at: datetime
    updated_at: datetime


class PartidaTimeResponse(BaseModel):
    """Response payload describing one team and its objectives in a stored match."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    partida_id: int
    team_id: int
    win: bool | None = None
    baron_first: bool | None = None
    baron_kills: int | None = None
    champion_first: bool | None = None
    champion_kills: int | None = None
    dragon_first: bool | None = None
    dragon_kills: int | None = None
    horde_first: bool | None = None
    horde_kills: int | None = None
    inhibitor_first: bool | None = None
    inhibitor_kills: int | None = None
    rift_herald_first: bool | None = None
    rift_herald_kills: int | None = None
    tower_first: bool | None = None
    tower_kills: int | None = None
    bans: list[dict[str, Any]] | None = None
    objectives: dict[str, Any] | None = None
    created_at: datetime
    updated_at: datetime


class PartidaDetalheResponse(PartidaResponse):
    """Response payload with match summary plus participants and teams."""

    participantes: list[PartidaParticipanteResponse] = Field(default_factory=list)
    times: list[PartidaTimeResponse] = Field(default_factory=list)


class PartidaTimelineParticipantFrameResponse(BaseModel):
    """Response payload describing one participant snapshot inside a timeline frame."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    partida_id: int
    frame_id: int
    frame_index: int
    participant_id: int
    timestamp: int | None = None
    current_gold: int | None = None
    total_gold: int | None = None
    level: int | None = None
    xp: int | None = None
    minions_killed: int | None = None
    jungle_minions_killed: int | None = None
    position: dict[str, Any] | None = None
    damage_stats: dict[str, Any] | None = None
    created_at: datetime
    updated_at: datetime


class PartidaTimelineEventResponse(BaseModel):
    """Response payload describing one timeline event."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    partida_id: int
    frame_id: int
    frame_index: int
    event_index: int
    timestamp: int | None = None
    real_timestamp: int | None = None
    event_type: str | None = None
    participant_id: int | None = None
    creator_id: int | None = None
    killer_id: int | None = None
    victim_id: int | None = None
    assisting_participant_ids: list[int] | None = None
    team_id: int | None = None
    item_id: int | None = None
    before_id: int | None = None
    after_id: int | None = None
    skill_slot: int | None = None
    level_up_type: str | None = None
    level: int | None = None
    monster_type: str | None = None
    monster_sub_type: str | None = None
    building_type: str | None = None
    tower_type: str | None = None
    lane_type: str | None = None
    ward_type: str | None = None
    kill_type: str | None = None
    winning_team: int | None = None
    position: dict[str, Any] | None = None
    created_at: datetime
    updated_at: datetime


class PartidaTimelineFrameResponse(BaseModel):
    """Response payload describing one timeline frame."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    partida_id: int
    frame_index: int
    timestamp: int | None = None
    participant_frames: list[PartidaTimelineParticipantFrameResponse] = Field(default_factory=list)
    events: list[PartidaTimelineEventResponse] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class PartidaTimelineResponse(BaseModel):
    """Response payload with all stored timeline rows for a match."""

    match_id: str
    frames: list[PartidaTimelineFrameResponse] = Field(default_factory=list)
