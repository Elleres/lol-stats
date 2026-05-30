"""Typed Riot ingestion snapshots derived from Cassiopeia objects."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, is_dataclass
from datetime import datetime, timedelta
from typing import Any


class JsonSnapshot:
    """Mixin for snapshots that can be stored in JSON columns."""

    def to_storage(self) -> dict[str, Any]:
        """
        Converts the snapshot into a JSON-safe dictionary.

        Parameters:
        ----------
        None

        Returns:
        -------
        dict[str, Any]
            JSON-compatible dictionary suitable for SQLite and PostgreSQL JSON columns.
        """
        return json_safe(asdict(self))


@dataclass(slots=True)
class AccountSnapshot(JsonSnapshot):
    """Cassiopeia-derived Riot account snapshot."""

    puuid: str
    game_name: str | None = None
    tag_line: str | None = None


@dataclass(slots=True)
class SummonerSnapshot(JsonSnapshot):
    """Cassiopeia-derived League summoner snapshot."""

    puuid: str
    summoner_id: str | None = None
    account_id: str | None = None
    profile_icon_id: int | None = None
    summoner_level: int | None = None


@dataclass(slots=True)
class CurrentGameParticipantSnapshot(JsonSnapshot):
    """Cassiopeia-derived active game participant snapshot."""

    puuid: str | None = None
    summoner_id: str | None = None
    summoner_name: str | None = None
    riot_id_game_name: str | None = None
    riot_id_tagline: str | None = None
    team_id: int | None = None
    team_position: str | None = None
    individual_position: str | None = None
    lane: str | None = None
    role: str | None = None
    champion_id: int | None = None
    champion_name: str | None = None
    summoner1_id: int | None = None
    summoner2_id: int | None = None
    is_bot: bool | None = None


@dataclass(slots=True)
class CurrentGameSnapshot(JsonSnapshot):
    """Cassiopeia-derived active game snapshot."""

    game_id: int | None = None
    platform_id: str | None = None
    game_mode: str | None = None
    game_type: str | None = None
    map_id: int | None = None
    queue_id: int | None = None
    game_start_timestamp_ms: int | None = None
    game_length_seconds: int | None = None
    observer_key: str | None = None
    participants: list[CurrentGameParticipantSnapshot] = field(default_factory=list)


@dataclass(slots=True)
class ParticipantSnapshot(JsonSnapshot):
    """Cassiopeia-derived match participant snapshot."""

    participant_id: int | None = None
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


@dataclass(slots=True)
class TeamObjectiveSnapshot(JsonSnapshot):
    """Cassiopeia-derived team objective snapshot."""

    first: bool | None = None
    kills: int | None = None


@dataclass(slots=True)
class TeamSnapshot(JsonSnapshot):
    """Cassiopeia-derived team snapshot."""

    team_id: int | None = None
    win: bool | None = None
    bans: list[dict[str, Any]] = field(default_factory=list)
    objectives: dict[str, TeamObjectiveSnapshot] = field(default_factory=dict)


@dataclass(slots=True)
class MatchSnapshot(JsonSnapshot):
    """Cassiopeia-derived match snapshot."""

    match_id: str
    data_version: str | None = None
    platform_id: str | None = None
    game_id: int | None = None
    game_name: str | None = None
    game_version: str | None = None
    map_id: int | None = None
    queue_id: int | None = None
    game_mode: str | None = None
    game_type: str | None = None
    game_creation_ms: int | None = None
    game_start_timestamp_ms: int | None = None
    game_end_timestamp_ms: int | None = None
    game_duration_seconds: int | None = None
    end_of_game_result: str | None = None
    tournament_code: str | None = None
    participants: list[ParticipantSnapshot] = field(default_factory=list)
    teams: list[TeamSnapshot] = field(default_factory=list)

    def participant_by_puuid(self, puuid: str) -> ParticipantSnapshot:
        """
        Finds a participant in this match by PUUID.

        Parameters:
        ----------
        puuid : str
            Globally unique Riot player identifier.

        Returns:
        -------
        ParticipantSnapshot
            Participant snapshot matching the supplied PUUID.
        """
        for participant in self.participants:
            if participant.puuid == puuid:
                return participant
        raise ValueError("Tracked player PUUID was not present in Cassiopeia match snapshot.")


@dataclass(slots=True)
class TimelineParticipantFrameSnapshot(JsonSnapshot):
    """Cassiopeia-derived participant frame snapshot."""

    participant_id: int | None = None
    current_gold: int | None = None
    total_gold: int | None = None
    level: int | None = None
    xp: int | None = None
    minions_killed: int | None = None
    jungle_minions_killed: int | None = None
    position: dict[str, Any] | None = None
    damage_stats: dict[str, Any] | None = None


@dataclass(slots=True)
class TimelineEventSnapshot(JsonSnapshot):
    """Cassiopeia-derived timeline event snapshot."""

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


@dataclass(slots=True)
class TimelineFrameSnapshot(JsonSnapshot):
    """Cassiopeia-derived timeline frame snapshot."""

    timestamp: int | None = None
    participant_frames: list[TimelineParticipantFrameSnapshot] = field(default_factory=list)
    events: list[TimelineEventSnapshot] = field(default_factory=list)


@dataclass(slots=True)
class TimelineSnapshot(JsonSnapshot):
    """Cassiopeia-derived match timeline snapshot."""

    match_id: str
    data_version: str | None = None
    frame_interval: int | None = None
    frames: list[TimelineFrameSnapshot] = field(default_factory=list)


def json_safe(value: Any) -> Any:
    """
    Converts nested values into JSON-compatible primitives.

    Parameters:
    ----------
    value : Any
        Value to serialize into a JSON-compatible shape.

    Returns:
    -------
    Any
        JSON-compatible value composed of dicts, lists, strings, numbers, booleans, and None.
    """
    if is_dataclass(value) and not isinstance(value, type):
        return json_safe(asdict(value))
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, timedelta):
        return int(value.total_seconds() * 1000)
    if isinstance(value, dict):
        return {str(key): json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [json_safe(item) for item in value]
    raw_value = getattr(value, "value", None)
    if raw_value is not None:
        return json_safe(raw_value)
    return str(value)
