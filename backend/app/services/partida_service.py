"""Business rules for match ingestion, querying, and basic statistics."""

from datetime import datetime
from typing import Any

from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session, selectinload

from app.models.jogador import Jogador
from app.models.partida import (
    Partida,
    PartidaParticipante,
    PartidaTime,
    PartidaTimelineEvent,
    PartidaTimelineFrame,
    PartidaTimelineParticipantFrame,
)
from app.services.jogador_service import sincronizar_jogador
from app.services.riot_api import RiotAPIClient

SUMMONERS_RIFT_MAP_ID = 11

PARTIDA_PARTICIPANTE_FIELDS = {
    "riot_id_game_name": "riotIdGameName",
    "riot_id_tagline": "riotIdTagline",
    "summoner_name": "summonerName",
    "summoner_id": "summonerId",
    "team_id": "teamId",
    "team_position": "teamPosition",
    "individual_position": "individualPosition",
    "lane": "lane",
    "role": "role",
    "champion_id": "championId",
    "champion_name": "championName",
    "champion_level": "champLevel",
    "summoner1_id": "summoner1Id",
    "summoner2_id": "summoner2Id",
    "item0": "item0",
    "item1": "item1",
    "item2": "item2",
    "item3": "item3",
    "item4": "item4",
    "item5": "item5",
    "item6": "item6",
    "kills": "kills",
    "deaths": "deaths",
    "assists": "assists",
    "win": "win",
    "total_minions_killed": "totalMinionsKilled",
    "neutral_minions_killed": "neutralMinionsKilled",
    "gold_earned": "goldEarned",
    "gold_spent": "goldSpent",
    "total_damage_dealt": "totalDamageDealt",
    "total_damage_dealt_to_champions": "totalDamageDealtToChampions",
    "total_damage_taken": "totalDamageTaken",
    "damage_dealt_to_objectives": "damageDealtToObjectives",
    "damage_dealt_to_turrets": "damageDealtToTurrets",
    "damage_self_mitigated": "damageSelfMitigated",
    "magic_damage_dealt_to_champions": "magicDamageDealtToChampions",
    "physical_damage_dealt_to_champions": "physicalDamageDealtToChampions",
    "true_damage_dealt_to_champions": "trueDamageDealtToChampions",
    "vision_score": "visionScore",
    "wards_placed": "wardsPlaced",
    "wards_killed": "wardsKilled",
    "detector_wards_placed": "detectorWardsPlaced",
    "first_blood_kill": "firstBloodKill",
    "first_blood_assist": "firstBloodAssist",
    "first_tower_kill": "firstTowerKill",
    "first_tower_assist": "firstTowerAssist",
    "double_kills": "doubleKills",
    "triple_kills": "tripleKills",
    "quadra_kills": "quadraKills",
    "penta_kills": "pentaKills",
    "largest_multi_kill": "largestMultiKill",
    "turret_kills": "turretKills",
    "inhibitor_kills": "inhibitorKills",
    "objectives_stolen": "objectivesStolen",
    "total_heal": "totalHeal",
    "total_heals_on_teammates": "totalHealsOnTeammates",
    "total_time_cc_dealt": "totalTimeCCDealt",
    "time_played": "timePlayed",
    "spell1_casts": "spell1Casts",
    "spell2_casts": "spell2Casts",
    "spell3_casts": "spell3Casts",
    "spell4_casts": "spell4Casts",
    "perks": "perks",
    "challenges": "challenges",
    "missions": "missions",
}

PARTIDA_RESUMO_FIELDS = {
    "champion_name": "championName",
    "champion_id": "championId",
    "champion_level": "champLevel",
    "team_id": "teamId",
    "team_position": "teamPosition",
    "individual_position": "individualPosition",
    "lane": "lane",
    "role": "role",
    "kills": "kills",
    "deaths": "deaths",
    "assists": "assists",
    "win": "win",
    "total_minions_killed": "totalMinionsKilled",
    "neutral_minions_killed": "neutralMinionsKilled",
    "gold_earned": "goldEarned",
    "total_damage_dealt_to_champions": "totalDamageDealtToChampions",
    "total_damage_taken": "totalDamageTaken",
    "vision_score": "visionScore",
    "wards_placed": "wardsPlaced",
    "wards_killed": "wardsKilled",
    "item0": "item0",
    "item1": "item1",
    "item2": "item2",
    "item3": "item3",
    "item4": "item4",
    "item5": "item5",
    "item6": "item6",
}


def sincronizar_partidas_jogador(
    db: Session,
    game_name: str,
    tag_line: str,
    platform_route: str,
    count: int = 10,
    include_timeline: bool = True,
    riot_client: RiotAPIClient | None = None,
) -> list[Partida]:
    """
    Collects recent matches for one Riot ID and stores match, participant, and team data.

    Parameters:
    ----------
    db : Session
        Active SQLAlchemy database session.
    game_name : str
        Riot ID game name.
    tag_line : str
        Riot ID tag line.
    platform_route : str
        Riot platform route used for League-specific endpoints.
    count : int
        Number of recent match IDs to request from Riot API.
    include_timeline : bool
        Whether to collect and store Match-V5 timeline frames and events.
    riot_client : RiotAPIClient | None
        Optional injected Riot API client for tests or custom configuration.

    Returns:
    -------
    list[Partida]
        Persisted match records enriched with full participant and team details.
    """
    client = riot_client or RiotAPIClient()
    jogador = sincronizar_jogador(db, game_name, tag_line, platform_route, client)
    match_ids = client.get_match_ids_by_puuid(jogador.puuid, jogador.regional_route, count=count)
    partidas = []

    for match_id in match_ids:
        payload = client.get_match(match_id, jogador.regional_route)
        if not _is_summoners_rift_payload(payload):
            continue

        partida = _upsert_partida(db, jogador, payload)
        if include_timeline:
            timeline_payload = client.get_match_timeline(match_id, jogador.regional_route)
            _upsert_timeline(db, partida, timeline_payload)
        partidas.append(partida)

    db.commit()
    for partida in partidas:
        db.refresh(partida)
    return partidas


def listar_partidas_jogador(db: Session, jogador_id: int, limit: int = 10, offset: int = 0) -> list[Partida]:
    """
    Lists stored matches for one tracked player.

    Parameters:
    ----------
    db : Session
        Active SQLAlchemy database session.
    jogador_id : int
        Primary key of the tracked player.
    limit : int
        Maximum number of stored matches to return.
    offset : int
        Number of ordered match records to skip before returning results.

    Returns:
    -------
    list[Partida]
        Stored match records ordered from newest to oldest.
    """
    statement = (
        select(Partida)
        .where(Partida.jogador_id == jogador_id)
        .where(Partida.map_id == SUMMONERS_RIFT_MAP_ID)
        .order_by(Partida.game_creation.desc(), Partida.created_at.desc())
        .offset(offset)
        .limit(limit)
    )
    return list(db.scalars(statement).all())


def obter_partida_por_match_id(db: Session, match_id: str) -> Partida | None:
    """
    Retrieves one stored match by Riot match ID.

    Parameters:
    ----------
    db : Session
        Active SQLAlchemy database session.
    match_id : str
        Riot match identifier.

    Returns:
    -------
    Partida | None
        Matching match record, or None when no record exists.
    """
    statement = select(Partida).where(
        Partida.match_id == match_id,
        Partida.map_id == SUMMONERS_RIFT_MAP_ID,
    )
    return db.scalars(statement).first()


def obter_detalhes_partida_por_match_id(db: Session, match_id: str) -> Partida | None:
    """
    Retrieves one stored match with normalized participant and team detail rows.

    Parameters:
    ----------
    db : Session
        Active SQLAlchemy database session.
    match_id : str
        Riot match identifier.

    Returns:
    -------
    Partida | None
        Matching match record with relationships loaded, or None when no record exists.
    """
    statement = (
        select(Partida)
        .options(selectinload(Partida.participantes), selectinload(Partida.times))
        .where(Partida.match_id == match_id, Partida.map_id == SUMMONERS_RIFT_MAP_ID)
    )
    return db.scalars(statement).first()


def obter_timeline_partida_por_match_id(db: Session, match_id: str) -> Partida | None:
    """
    Retrieves one stored match with timeline frames, participant snapshots, and events.

    Parameters:
    ----------
    db : Session
        Active SQLAlchemy database session.
    match_id : str
        Riot match identifier.

    Returns:
    -------
    Partida | None
        Matching match record with timeline relationships loaded, or None when absent.
    """
    statement = (
        select(Partida)
        .options(
            selectinload(Partida.timeline_frames).selectinload(PartidaTimelineFrame.participant_frames),
            selectinload(Partida.timeline_frames).selectinload(PartidaTimelineFrame.events),
        )
        .where(Partida.match_id == match_id, Partida.map_id == SUMMONERS_RIFT_MAP_ID)
    )
    return db.scalars(statement).first()


def remover_partidas_fora_summoners_rift(db: Session) -> int:
    """
    Deletes stored matches that are not Summoner's Rift along with dependent detail rows.

    Parameters:
    ----------
    db : Session
        Active SQLAlchemy database session.

    Returns:
    -------
    int
        Number of parent match records removed from the local database.
    """
    partida_ids = list(
        db.scalars(
            select(Partida.id).where(
                or_(Partida.map_id != SUMMONERS_RIFT_MAP_ID, Partida.map_id.is_(None)),
            )
        ).all()
    )
    if not partida_ids:
        return 0

    db.execute(delete(PartidaTimelineEvent).where(PartidaTimelineEvent.partida_id.in_(partida_ids)))
    db.execute(
        delete(PartidaTimelineParticipantFrame).where(
            PartidaTimelineParticipantFrame.partida_id.in_(partida_ids),
        )
    )
    db.execute(delete(PartidaTimelineFrame).where(PartidaTimelineFrame.partida_id.in_(partida_ids)))
    db.execute(delete(PartidaTime).where(PartidaTime.partida_id.in_(partida_ids)))
    db.execute(delete(PartidaParticipante).where(PartidaParticipante.partida_id.in_(partida_ids)))
    db.execute(delete(Partida).where(Partida.id.in_(partida_ids)))
    db.commit()
    return len(partida_ids)


def calcular_estatisticas_jogador(db: Session, jogador: Jogador) -> dict[str, float | int]:
    """
    Computes simple aggregate statistics from locally stored matches.

    Parameters:
    ----------
    db : Session
        Active SQLAlchemy database session.
    jogador : Jogador
        Tracked player whose local match records will be summarized.

    Returns:
    -------
    dict[str, float | int]
        Totals, win rate, and average KDA components for the tracked player.
    """
    partidas = listar_partidas_jogador(db, jogador.id, limit=500)
    total = len(partidas)
    vitorias = sum(1 for partida in partidas if partida.win is True)
    derrotas = sum(1 for partida in partidas if partida.win is False)
    kills = sum(partida.kills or 0 for partida in partidas)
    deaths = sum(partida.deaths or 0 for partida in partidas)
    assists = sum(partida.assists or 0 for partida in partidas)

    return {
        "total_partidas": total,
        "vitorias": vitorias,
        "derrotas": derrotas,
        "win_rate": round((vitorias / total) * 100, 2) if total else 0.0,
        "media_kills": round(kills / total, 2) if total else 0.0,
        "media_deaths": round(deaths / total, 2) if total else 0.0,
        "media_assists": round(assists / total, 2) if total else 0.0,
    }


def _is_summoners_rift_payload(payload: dict[str, Any]) -> bool:
    """
    Checks whether a Match-V5 payload belongs to Summoner's Rift.

    Parameters:
    ----------
    payload : dict[str, Any]
        Full Match-V5 payload returned by Riot API.

    Returns:
    -------
    bool
        True when the payload has Riot map ID 11, otherwise False.
    """
    return payload.get("info", {}).get("mapId") == SUMMONERS_RIFT_MAP_ID


def _upsert_partida(db: Session, jogador: Jogador, payload: dict[str, Any]) -> Partida:
    """
    Creates or updates match, participant, and team records from a Match-V5 payload.

    Parameters:
    ----------
    db : Session
        Active SQLAlchemy database session.
    jogador : Jogador
        Tracked player associated with the ingestion request.
    payload : dict[str, Any]
        Full Match-V5 payload returned by Riot API.

    Returns:
    -------
    Partida
        Persisted match record from the tracked player's perspective.
    """
    metadata = payload.get("metadata", {})
    info = payload.get("info", {})
    match_id = metadata["matchId"]
    participant = _extrair_participante(payload, jogador.puuid)
    statement = select(Partida).where(
        Partida.match_id == match_id,
        Partida.jogador_id == jogador.id,
    )
    partida = db.scalars(statement).first()

    if partida is None:
        partida = Partida(match_id=match_id, jogador_id=jogador.id, raw_payload=payload)
        db.add(partida)

    partida.data_version = metadata.get("dataVersion")
    partida.platform_id = info.get("platformId")
    partida.game_id = info.get("gameId")
    partida.game_name = info.get("gameName")
    partida.game_version = info.get("gameVersion")
    partida.map_id = info.get("mapId")
    partida.queue_id = info.get("queueId")
    partida.game_mode = info.get("gameMode")
    partida.game_type = info.get("gameType")
    partida.game_creation = _datetime_from_millis(info.get("gameCreation"))
    partida.game_start_timestamp = _datetime_from_millis(info.get("gameStartTimestamp"))
    partida.game_end_timestamp = _datetime_from_millis(info.get("gameEndTimestamp"))
    partida.game_duration_seconds = info.get("gameDuration")
    partida.end_of_game_result = info.get("endOfGameResult")
    partida.tournament_code = info.get("tournamentCode")
    partida.raw_payload = payload
    _copy_payload_fields(partida, participant, PARTIDA_RESUMO_FIELDS)

    db.flush()
    _upsert_participantes(db, partida, info.get("participants", []))
    _upsert_times(db, partida, info.get("teams", []))
    return partida


def _upsert_participantes(
    db: Session,
    partida: Partida,
    participantes_payload: list[dict[str, Any]],
) -> None:
    """
    Creates, updates, or removes normalized participant rows for one match.

    Parameters:
    ----------
    db : Session
        Active SQLAlchemy database session.
    partida : Partida
        Persisted match record associated with the participant payloads.
    participantes_payload : list[dict[str, Any]]
        Participant entries from the Match-V5 info payload.

    Returns:
    -------
    None
        The function persists participant rows as a side effect.
    """
    existing = {
        participante.participant_id: participante
        for participante in db.scalars(
            select(PartidaParticipante).where(PartidaParticipante.partida_id == partida.id)
        ).all()
    }
    seen_participant_ids = set()

    for participant_payload in participantes_payload:
        participant_id = participant_payload.get("participantId")
        if participant_id is None:
            continue

        seen_participant_ids.add(participant_id)
        participante = existing.get(participant_id)
        if participante is None:
            participante = PartidaParticipante(
                partida_id=partida.id,
                participant_id=participant_id,
                raw_payload=participant_payload,
            )
            db.add(participante)

        participante.puuid = participant_payload.get("puuid")
        participante.raw_payload = participant_payload
        _copy_payload_fields(participante, participant_payload, PARTIDA_PARTICIPANTE_FIELDS)

    for participant_id, participante in existing.items():
        if participant_id not in seen_participant_ids:
            db.delete(participante)


def _upsert_times(db: Session, partida: Partida, times_payload: list[dict[str, Any]]) -> None:
    """
    Creates, updates, or removes normalized team rows for one match.

    Parameters:
    ----------
    db : Session
        Active SQLAlchemy database session.
    partida : Partida
        Persisted match record associated with the team payloads.
    times_payload : list[dict[str, Any]]
        Team entries from the Match-V5 info payload.

    Returns:
    -------
    None
        The function persists team rows as a side effect.
    """
    existing = {
        time.team_id: time
        for time in db.scalars(select(PartidaTime).where(PartidaTime.partida_id == partida.id)).all()
    }
    seen_team_ids = set()

    for team_payload in times_payload:
        team_id = team_payload.get("teamId")
        if team_id is None:
            continue

        seen_team_ids.add(team_id)
        time = existing.get(team_id)
        if time is None:
            time = PartidaTime(partida_id=partida.id, team_id=team_id, raw_payload=team_payload)
            db.add(time)

        objectives = team_payload.get("objectives", {})
        time.win = team_payload.get("win")
        time.bans = team_payload.get("bans")
        time.objectives = objectives
        time.raw_payload = team_payload
        _copy_objective_fields(time, objectives)

    for team_id, time in existing.items():
        if team_id not in seen_team_ids:
            db.delete(time)


def _upsert_timeline(db: Session, partida: Partida, timeline_payload: dict[str, Any]) -> None:
    """
    Replaces timeline frames, participant snapshots, and events for one match.

    Parameters:
    ----------
    db : Session
        Active SQLAlchemy database session.
    partida : Partida
        Persisted match record associated with the timeline payload.
    timeline_payload : dict[str, Any]
        Full Match-V5 timeline payload returned by Riot API.

    Returns:
    -------
    None
        The function persists normalized timeline rows as a side effect.
    """
    _delete_existing_timeline(db, partida)
    frames_payload = timeline_payload.get("info", {}).get("frames", [])
    event_index = 0

    for frame_index, frame_payload in enumerate(frames_payload):
        frame = PartidaTimelineFrame(
            partida_id=partida.id,
            frame_index=frame_index,
            timestamp=frame_payload.get("timestamp"),
            raw_payload=frame_payload,
        )
        db.add(frame)
        db.flush()

        _insert_timeline_participant_frames(db, partida, frame, frame_payload)
        for event_payload in frame_payload.get("events", []):
            _insert_timeline_event(db, partida, frame, frame_index, event_index, event_payload)
            event_index += 1


def _delete_existing_timeline(db: Session, partida: Partida) -> None:
    """
    Deletes old timeline rows for one match before inserting refreshed data.

    Parameters:
    ----------
    db : Session
        Active SQLAlchemy database session.
    partida : Partida
        Persisted match record whose timeline will be replaced.

    Returns:
    -------
    None
        The function deletes timeline rows as a side effect.
    """
    for event in db.scalars(
        select(PartidaTimelineEvent).where(PartidaTimelineEvent.partida_id == partida.id)
    ).all():
        db.delete(event)
    for participant_frame in db.scalars(
        select(PartidaTimelineParticipantFrame).where(
            PartidaTimelineParticipantFrame.partida_id == partida.id
        )
    ).all():
        db.delete(participant_frame)
    for frame in db.scalars(
        select(PartidaTimelineFrame).where(PartidaTimelineFrame.partida_id == partida.id)
    ).all():
        db.delete(frame)
    db.flush()


def _insert_timeline_participant_frames(
    db: Session,
    partida: Partida,
    frame: PartidaTimelineFrame,
    frame_payload: dict[str, Any],
) -> None:
    """
    Inserts participant snapshots for one timeline frame.

    Parameters:
    ----------
    db : Session
        Active SQLAlchemy database session.
    partida : Partida
        Persisted match record associated with the timeline frame.
    frame : PartidaTimelineFrame
        Persisted timeline frame record.
    frame_payload : dict[str, Any]
        Frame payload from Riot timeline data.

    Returns:
    -------
    None
        The function inserts participant frame rows as a side effect.
    """
    participant_frames = frame_payload.get("participantFrames", {})
    for participant_id_value, participant_frame_payload in participant_frames.items():
        participant_id = _safe_int(participant_id_value)
        if participant_id is None:
            continue

        db.add(
            PartidaTimelineParticipantFrame(
                partida_id=partida.id,
                frame_id=frame.id,
                frame_index=frame.frame_index,
                participant_id=participant_id,
                timestamp=frame.timestamp,
                current_gold=participant_frame_payload.get("currentGold"),
                total_gold=participant_frame_payload.get("totalGold"),
                level=participant_frame_payload.get("level"),
                xp=participant_frame_payload.get("xp"),
                minions_killed=participant_frame_payload.get("minionsKilled"),
                jungle_minions_killed=participant_frame_payload.get("jungleMinionsKilled"),
                position=participant_frame_payload.get("position"),
                damage_stats=participant_frame_payload.get("damageStats"),
                raw_payload=participant_frame_payload,
            )
        )


def _insert_timeline_event(
    db: Session,
    partida: Partida,
    frame: PartidaTimelineFrame,
    frame_index: int,
    event_index: int,
    event_payload: dict[str, Any],
) -> None:
    """
    Inserts one normalized timeline event row.

    Parameters:
    ----------
    db : Session
        Active SQLAlchemy database session.
    partida : Partida
        Persisted match record associated with the event.
    frame : PartidaTimelineFrame
        Persisted timeline frame record containing the event.
    frame_index : int
        Zero-based frame position in the timeline payload.
    event_index : int
        Zero-based event position across all frames in the match timeline.
    event_payload : dict[str, Any]
        Event payload from Riot timeline data.

    Returns:
    -------
    None
        The function inserts one timeline event row as a side effect.
    """
    db.add(
        PartidaTimelineEvent(
            partida_id=partida.id,
            frame_id=frame.id,
            frame_index=frame_index,
            event_index=event_index,
            timestamp=event_payload.get("timestamp"),
            real_timestamp=event_payload.get("realTimestamp"),
            event_type=event_payload.get("type"),
            participant_id=event_payload.get("participantId"),
            creator_id=event_payload.get("creatorId"),
            killer_id=event_payload.get("killerId"),
            victim_id=event_payload.get("victimId"),
            assisting_participant_ids=event_payload.get("assistingParticipantIds"),
            team_id=event_payload.get("teamId"),
            item_id=event_payload.get("itemId"),
            before_id=event_payload.get("beforeId"),
            after_id=event_payload.get("afterId"),
            skill_slot=event_payload.get("skillSlot"),
            level_up_type=event_payload.get("levelUpType"),
            level=event_payload.get("level"),
            monster_type=event_payload.get("monsterType"),
            monster_sub_type=event_payload.get("monsterSubType"),
            building_type=event_payload.get("buildingType"),
            tower_type=event_payload.get("towerType"),
            lane_type=event_payload.get("laneType"),
            ward_type=event_payload.get("wardType"),
            kill_type=event_payload.get("killType"),
            winning_team=event_payload.get("winningTeam"),
            position=event_payload.get("position"),
            raw_payload=event_payload,
        )
    )


def _copy_objective_fields(time: PartidaTime, objectives: dict[str, Any]) -> None:
    """
    Copies team objective first/kill counters from Riot payload into ORM columns.

    Parameters:
    ----------
    time : PartidaTime
        Team row being updated.
    objectives : dict[str, Any]
        Objective summary from a Match-V5 team payload.

    Returns:
    -------
    None
        The function mutates the supplied team ORM object.
    """
    objective_map = {
        "baron": "baron",
        "champion": "champion",
        "dragon": "dragon",
        "horde": "horde",
        "inhibitor": "inhibitor",
        "riftHerald": "rift_herald",
        "tower": "tower",
    }
    for riot_key, attr_prefix in objective_map.items():
        objective_payload = objectives.get(riot_key, {})
        setattr(time, f"{attr_prefix}_first", objective_payload.get("first"))
        setattr(time, f"{attr_prefix}_kills", objective_payload.get("kills"))


def _copy_payload_fields(target: Any, payload: dict[str, Any], field_map: dict[str, str]) -> None:
    """
    Copies selected Riot camelCase payload keys into snake_case ORM attributes.

    Parameters:
    ----------
    target : Any
        ORM object receiving mapped values.
    payload : dict[str, Any]
        Riot API payload containing source values.
    field_map : dict[str, str]
        Mapping of target attribute names to Riot payload keys.

    Returns:
    -------
    None
        The function mutates the supplied ORM object.
    """
    for target_field, payload_key in field_map.items():
        setattr(target, target_field, payload.get(payload_key))


def _extrair_participante(payload: dict[str, Any], puuid: str) -> dict[str, Any]:
    """
    Extracts the tracked participant from a full Match-V5 payload.

    Parameters:
    ----------
    payload : dict[str, Any]
        Full Match-V5 payload returned by Riot API.
    puuid : str
        Globally unique Riot player identifier.

    Returns:
    -------
    dict[str, Any]
        Participant payload corresponding to the supplied PUUID.
    """
    participants = payload.get("info", {}).get("participants", [])
    for participant in participants:
        if participant.get("puuid") == puuid:
            return participant
    raise ValueError("Tracked player PUUID was not present in Riot match payload.")


def _safe_int(value: Any) -> int | None:
    """
    Converts a value to int when possible.

    Parameters:
    ----------
    value : Any
        Value that may represent an integer.

    Returns:
    -------
    int | None
        Integer value when conversion succeeds, otherwise None.
    """
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _datetime_from_millis(value: int | None) -> datetime | None:
    """
    Converts Riot epoch milliseconds to a UTC datetime.

    Parameters:
    ----------
    value : int | None
        Epoch milliseconds returned by Riot API.

    Returns:
    -------
    datetime | None
        UTC datetime when a value is provided, otherwise None.
    """
    if value is None:
        return None
    return datetime.utcfromtimestamp(value / 1000)
