"""Business rules for match ingestion, querying, and basic statistics."""

from datetime import UTC, datetime, timedelta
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
from app.services.riot_api import RiotAPIClient, RiotDataProvider
from app.services.riot_snapshots import (
    MatchSnapshot,
    ParticipantSnapshot,
    TeamObjectiveSnapshot,
    TeamSnapshot,
    TimelineEventSnapshot,
    TimelineFrameSnapshot,
    TimelineParticipantFrameSnapshot,
    TimelineSnapshot,
)

SUMMONERS_RIFT_MAP_ID = 11
DEFAULT_MATCH_ID_PAGE_SIZE = 100
DEFAULT_NEW_MATCH_MAX_PAGES = 5
DEFAULT_NEW_MATCH_LIMIT = 100
DEFAULT_OLDER_MATCH_MAX_PAGES = 5
DEFAULT_OLDER_DETAIL_ATTEMPT_LIMIT = 50

PARTIDA_PARTICIPANTE_FIELDS = (
    "riot_id_game_name",
    "riot_id_tagline",
    "summoner_name",
    "summoner_id",
    "team_id",
    "team_position",
    "individual_position",
    "lane",
    "role",
    "champion_id",
    "champion_name",
    "champion_level",
    "summoner1_id",
    "summoner2_id",
    "item0",
    "item1",
    "item2",
    "item3",
    "item4",
    "item5",
    "item6",
    "kills",
    "deaths",
    "assists",
    "win",
    "total_minions_killed",
    "neutral_minions_killed",
    "gold_earned",
    "gold_spent",
    "total_damage_dealt",
    "total_damage_dealt_to_champions",
    "total_damage_taken",
    "damage_dealt_to_objectives",
    "damage_dealt_to_turrets",
    "damage_self_mitigated",
    "magic_damage_dealt_to_champions",
    "physical_damage_dealt_to_champions",
    "true_damage_dealt_to_champions",
    "vision_score",
    "wards_placed",
    "wards_killed",
    "detector_wards_placed",
    "first_blood_kill",
    "first_blood_assist",
    "first_tower_kill",
    "first_tower_assist",
    "double_kills",
    "triple_kills",
    "quadra_kills",
    "penta_kills",
    "largest_multi_kill",
    "turret_kills",
    "inhibitor_kills",
    "objectives_stolen",
    "total_heal",
    "total_heals_on_teammates",
    "total_time_cc_dealt",
    "time_played",
    "spell1_casts",
    "spell2_casts",
    "spell3_casts",
    "spell4_casts",
    "perks",
    "challenges",
    "missions",
)

PARTIDA_RESUMO_FIELDS = (
    "champion_name",
    "champion_id",
    "champion_level",
    "team_id",
    "team_position",
    "individual_position",
    "lane",
    "role",
    "kills",
    "deaths",
    "assists",
    "win",
    "total_minions_killed",
    "neutral_minions_killed",
    "gold_earned",
    "total_damage_dealt_to_champions",
    "total_damage_taken",
    "vision_score",
    "wards_placed",
    "wards_killed",
    "item0",
    "item1",
    "item2",
    "item3",
    "item4",
    "item5",
    "item6",
)


def sincronizar_partidas_jogador(
    db: Session,
    game_name: str,
    tag_line: str,
    platform_route: str,
    count: int = 10,
    include_timeline: bool = True,
    riot_client: RiotDataProvider | None = None,
) -> list[Partida]:
    """
    Collects only new matches for one Riot ID and stores normalized match data.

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
    riot_client : RiotDataProvider | None
        Optional injected Riot data provider for tests or custom configuration.

    Returns:
    -------
    list[Partida]
        Persisted match records enriched with full participant and team details.
    """
    client = riot_client or RiotAPIClient()
    jogador = sincronizar_jogador(db, game_name, tag_line, platform_route, client)
    known_match_ids = _listar_match_ids_salvos_jogador(db, jogador.id)
    latest_match = _obter_partida_mais_recente_salva(db, jogador.id)
    if latest_match is None:
        match_ids = client.get_match_ids_by_puuid(jogador.puuid, jogador.platform_route, count=count)
    else:
        match_ids = _coletar_match_ids_novos(client, jogador, known_match_ids, latest_match)

    partidas = []

    for match_id in match_ids:
        if match_id in known_match_ids:
            continue

        match_snapshot = client.get_match(match_id, jogador.platform_route)
        if not _is_summoners_rift_match(match_snapshot):
            continue

        partida = _upsert_partida(db, jogador, match_snapshot)
        if include_timeline:
            timeline_snapshot = client.get_match_timeline(match_id, jogador.platform_route)
            _upsert_timeline(db, partida, timeline_snapshot)
        partidas.append(partida)
        known_match_ids.add(match_id)

    db.commit()
    for partida in partidas:
        db.refresh(partida)
    return partidas


def carregar_partidas_antigas_jogador(
    db: Session,
    jogador_id: int,
    limit: int = 10,
    include_timeline: bool = True,
    riot_client: RiotDataProvider | None = None,
) -> list[Partida]:
    """
    Collects the next older Summoner's Rift matches for one tracked player.

    Parameters:
    ----------
    db : Session
        Active SQLAlchemy database session.
    jogador_id : int
        Primary key of the tracked player.
    limit : int
        Maximum number of Summoner's Rift matches to store in this page.
    include_timeline : bool
        Whether to collect and store Match-V5 timeline frames and events.
    riot_client : RiotDataProvider | None
        Optional injected Riot data provider for tests or custom configuration.

    Returns:
    -------
    list[Partida]
        Older match records persisted in the local database.
    """
    jogador = db.get(Jogador, jogador_id)
    if jogador is None:
        raise ValueError("Jogador não encontrado.")

    client = riot_client or RiotAPIClient()
    known_match_ids = _listar_match_ids_salvos_jogador(db, jogador.id)
    oldest_match = _obter_partida_mais_antiga_salva(db, jogador.id)
    end_time = _reference_time_for_match(oldest_match, before=True) if oldest_match else None
    partidas: list[Partida] = []
    detail_attempts = 0

    for page_index in range(DEFAULT_OLDER_MATCH_MAX_PAGES):
        page_match_ids = client.get_match_ids_by_puuid(
            jogador.puuid,
            jogador.platform_route,
            start=page_index * DEFAULT_MATCH_ID_PAGE_SIZE,
            count=DEFAULT_MATCH_ID_PAGE_SIZE,
            end_time=end_time,
        )
        if not page_match_ids:
            break

        for match_id in page_match_ids:
            if match_id in known_match_ids:
                continue
            if detail_attempts >= DEFAULT_OLDER_DETAIL_ATTEMPT_LIMIT:
                break

            detail_attempts += 1
            match_snapshot = client.get_match(match_id, jogador.platform_route)
            if not _is_summoners_rift_match(match_snapshot):
                continue

            partida = _upsert_partida(db, jogador, match_snapshot)
            if include_timeline:
                timeline_snapshot = client.get_match_timeline(match_id, jogador.platform_route)
                _upsert_timeline(db, partida, timeline_snapshot)
            partidas.append(partida)
            known_match_ids.add(match_id)

            if len(partidas) >= limit:
                break

        if len(partidas) >= limit or detail_attempts >= DEFAULT_OLDER_DETAIL_ATTEMPT_LIMIT:
            break
        if len(page_match_ids) < DEFAULT_MATCH_ID_PAGE_SIZE:
            break

    db.commit()
    for partida in partidas:
        db.refresh(partida)
    return partidas


def _listar_match_ids_salvos_jogador(db: Session, jogador_id: int) -> set[str]:
    """
    Lists locally stored Summoner's Rift match IDs for one tracked player.

    Parameters:
    ----------
    db : Session
        Active SQLAlchemy database session.
    jogador_id : int
        Primary key of the tracked player.

    Returns:
    -------
    set[str]
        Match IDs already stored locally for the tracked player.
    """
    statement = select(Partida.match_id).where(
        Partida.jogador_id == jogador_id,
        Partida.map_id == SUMMONERS_RIFT_MAP_ID,
    )
    return set(db.scalars(statement).all())


def _coletar_match_ids_novos(
    client: RiotDataProvider,
    jogador: Jogador,
    known_match_ids: set[str],
    latest_match: Partida,
) -> list[str]:
    """
    Finds match IDs newer than the latest locally stored match.

    Parameters:
    ----------
    client : RiotDataProvider
        Riot data provider used to request paginated match IDs.
    jogador : Jogador
        Tracked player whose PUUID and platform route will be used.
    known_match_ids : set[str]
        Match IDs already stored before this sync run starts.
    latest_match : Partida
        Most recent locally stored match used as a time anchor.

    Returns:
    -------
    list[str]
        Ordered new match IDs to fetch, newest to oldest.
    """
    start_time = _reference_time_for_match(latest_match, before=False)
    new_match_ids: list[str] = []

    for page_index in range(DEFAULT_NEW_MATCH_MAX_PAGES):
        page_match_ids = client.get_match_ids_by_puuid(
            jogador.puuid,
            jogador.platform_route,
            start=page_index * DEFAULT_MATCH_ID_PAGE_SIZE,
            count=DEFAULT_MATCH_ID_PAGE_SIZE,
            start_time=start_time,
        )
        if not page_match_ids:
            break

        for match_id in page_match_ids:
            if match_id in known_match_ids:
                continue

            new_match_ids.append(match_id)
            if len(new_match_ids) >= DEFAULT_NEW_MATCH_LIMIT:
                return new_match_ids

        if len(page_match_ids) < DEFAULT_MATCH_ID_PAGE_SIZE:
            break

    return new_match_ids


def _obter_partida_mais_recente_salva(db: Session, jogador_id: int) -> Partida | None:
    """
    Retrieves the newest stored Summoner's Rift match for one tracked player.

    Parameters:
    ----------
    db : Session
        Active SQLAlchemy database session.
    jogador_id : int
        Primary key of the tracked player.

    Returns:
    -------
    Partida | None
        Newest stored match, or None when the player has no stored matches.
    """
    statement = (
        select(Partida)
        .where(Partida.jogador_id == jogador_id, Partida.map_id == SUMMONERS_RIFT_MAP_ID)
        .order_by(Partida.game_creation.desc(), Partida.created_at.desc())
        .limit(1)
    )
    return db.scalars(statement).first()


def _obter_partida_mais_antiga_salva(db: Session, jogador_id: int) -> Partida | None:
    """
    Retrieves the oldest stored Summoner's Rift match for one tracked player.

    Parameters:
    ----------
    db : Session
        Active SQLAlchemy database session.
    jogador_id : int
        Primary key of the tracked player.

    Returns:
    -------
    Partida | None
        Oldest stored match, or None when the player has no stored matches.
    """
    statement = (
        select(Partida)
        .where(Partida.jogador_id == jogador_id, Partida.map_id == SUMMONERS_RIFT_MAP_ID)
        .order_by(Partida.game_creation.asc(), Partida.created_at.asc())
        .limit(1)
    )
    return db.scalars(statement).first()


def _reference_time_for_match(partida: Partida | None, before: bool) -> datetime | None:
    """
    Builds a Riot match-history time filter from a locally stored match.

    Parameters:
    ----------
    partida : Partida | None
        Stored match that acts as a pagination anchor.
    before : bool
        Whether the returned timestamp should be just before the anchor.

    Returns:
    -------
    datetime | None
        UTC-naive timestamp adjusted by one millisecond, or None without an anchor.
    """
    if partida is None:
        return None

    reference = partida.game_start_timestamp or partida.game_creation
    if reference is None:
        return None

    delta = timedelta(milliseconds=1)
    return reference - delta if before else reference + delta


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


def _is_summoners_rift_match(match_snapshot: MatchSnapshot) -> bool:
    """
    Checks whether a typed match snapshot belongs to Summoner's Rift.

    Parameters:
    ----------
    match_snapshot : MatchSnapshot
        Match snapshot returned by the Riot data provider.

    Returns:
    -------
    bool
        True when the snapshot has Riot map ID 11, otherwise False.
    """
    return match_snapshot.map_id == SUMMONERS_RIFT_MAP_ID


def _upsert_partida(db: Session, jogador: Jogador, match_snapshot: MatchSnapshot) -> Partida:
    """
    Creates or updates match, participant, and team records from a typed match snapshot.

    Parameters:
    ----------
    db : Session
        Active SQLAlchemy database session.
    jogador : Jogador
        Tracked player associated with the ingestion request.
    match_snapshot : MatchSnapshot
        Full match snapshot returned by the Riot data provider.

    Returns:
    -------
    Partida
        Persisted match record from the tracked player's perspective.
    """
    match_id = match_snapshot.match_id
    participant = match_snapshot.participant_by_puuid(jogador.puuid)
    statement = select(Partida).where(
        Partida.match_id == match_id,
        Partida.jogador_id == jogador.id,
    )
    partida = db.scalars(statement).first()

    if partida is None:
        partida = Partida(match_id=match_id, jogador_id=jogador.id, raw_payload=match_snapshot.to_storage())
        db.add(partida)

    partida.data_version = match_snapshot.data_version
    partida.platform_id = match_snapshot.platform_id
    partida.game_id = match_snapshot.game_id
    partida.game_name = match_snapshot.game_name
    partida.game_version = match_snapshot.game_version
    partida.map_id = match_snapshot.map_id
    partida.queue_id = match_snapshot.queue_id
    partida.game_mode = match_snapshot.game_mode
    partida.game_type = match_snapshot.game_type
    partida.game_creation = _datetime_from_millis(match_snapshot.game_creation_ms)
    partida.game_start_timestamp = _datetime_from_millis(match_snapshot.game_start_timestamp_ms)
    partida.game_end_timestamp = _datetime_from_millis(match_snapshot.game_end_timestamp_ms)
    partida.game_duration_seconds = match_snapshot.game_duration_seconds
    partida.end_of_game_result = match_snapshot.end_of_game_result
    partida.tournament_code = match_snapshot.tournament_code
    partida.raw_payload = match_snapshot.to_storage()
    _copy_snapshot_fields(partida, participant, PARTIDA_RESUMO_FIELDS)

    db.flush()
    _upsert_participantes(db, partida, match_snapshot.participants)
    _upsert_times(db, partida, match_snapshot.teams)
    return partida


def _upsert_participantes(
    db: Session,
    partida: Partida,
    participantes: list[ParticipantSnapshot],
) -> None:
    """
    Creates, updates, or removes normalized participant rows for one match.

    Parameters:
    ----------
    db : Session
        Active SQLAlchemy database session.
    partida : Partida
        Persisted match record associated with the participant snapshots.
    participantes : list[ParticipantSnapshot]
        Participant snapshots from the provider match snapshot.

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

    for participant_snapshot in participantes:
        participant_id = participant_snapshot.participant_id
        if participant_id is None:
            continue

        seen_participant_ids.add(participant_id)
        participante = existing.get(participant_id)
        if participante is None:
            participante = PartidaParticipante(
                partida_id=partida.id,
                participant_id=participant_id,
                raw_payload=participant_snapshot.to_storage(),
            )
            db.add(participante)

        participante.puuid = participant_snapshot.puuid
        participante.raw_payload = participant_snapshot.to_storage()
        _copy_snapshot_fields(participante, participant_snapshot, PARTIDA_PARTICIPANTE_FIELDS)

    for participant_id, participante in existing.items():
        if participant_id not in seen_participant_ids:
            db.delete(participante)


def _upsert_times(db: Session, partida: Partida, times: list[TeamSnapshot]) -> None:
    """
    Creates, updates, or removes normalized team rows for one match.

    Parameters:
    ----------
    db : Session
        Active SQLAlchemy database session.
    partida : Partida
        Persisted match record associated with the team snapshots.
    times : list[TeamSnapshot]
        Team snapshots from the provider match snapshot.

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

    for team_snapshot in times:
        team_id = team_snapshot.team_id
        if team_id is None:
            continue

        seen_team_ids.add(team_id)
        time = existing.get(team_id)
        if time is None:
            time = PartidaTime(partida_id=partida.id, team_id=team_id, raw_payload=team_snapshot.to_storage())
            db.add(time)

        objectives = _objectives_to_storage(team_snapshot.objectives)
        time.win = team_snapshot.win
        time.bans = team_snapshot.bans
        time.objectives = objectives
        time.raw_payload = team_snapshot.to_storage()
        _copy_objective_fields(time, objectives)

    for team_id, time in existing.items():
        if team_id not in seen_team_ids:
            db.delete(time)


def _upsert_timeline(db: Session, partida: Partida, timeline_snapshot: TimelineSnapshot) -> None:
    """
    Replaces timeline frames, participant snapshots, and events for one match.

    Parameters:
    ----------
    db : Session
        Active SQLAlchemy database session.
    partida : Partida
        Persisted match record associated with the timeline snapshot.
    timeline_snapshot : TimelineSnapshot
        Full timeline snapshot returned by the Riot data provider.

    Returns:
    -------
    None
        The function persists normalized timeline rows as a side effect.
    """
    _delete_existing_timeline(db, partida)
    event_index = 0

    for frame_index, frame_snapshot in enumerate(timeline_snapshot.frames):
        frame = PartidaTimelineFrame(
            partida_id=partida.id,
            frame_index=frame_index,
            timestamp=frame_snapshot.timestamp,
            raw_payload=frame_snapshot.to_storage(),
        )
        db.add(frame)
        db.flush()

        _insert_timeline_participant_frames(db, partida, frame, frame_snapshot)
        for event_snapshot in frame_snapshot.events:
            _insert_timeline_event(db, partida, frame, frame_index, event_index, event_snapshot)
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
    frame_snapshot: TimelineFrameSnapshot,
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
    frame_snapshot : TimelineFrameSnapshot
        Timeline frame snapshot from the provider.

    Returns:
    -------
    None
        The function inserts participant frame rows as a side effect.
    """
    for participant_frame_snapshot in frame_snapshot.participant_frames:
        participant_id = participant_frame_snapshot.participant_id
        if participant_id is None:
            continue

        db.add(
            PartidaTimelineParticipantFrame(
                partida_id=partida.id,
                frame_id=frame.id,
                frame_index=frame.frame_index,
                participant_id=participant_id,
                timestamp=frame.timestamp,
                current_gold=participant_frame_snapshot.current_gold,
                total_gold=participant_frame_snapshot.total_gold,
                level=participant_frame_snapshot.level,
                xp=participant_frame_snapshot.xp,
                minions_killed=participant_frame_snapshot.minions_killed,
                jungle_minions_killed=participant_frame_snapshot.jungle_minions_killed,
                position=participant_frame_snapshot.position,
                damage_stats=participant_frame_snapshot.damage_stats,
                raw_payload=participant_frame_snapshot.to_storage(),
            )
        )


def _insert_timeline_event(
    db: Session,
    partida: Partida,
    frame: PartidaTimelineFrame,
    frame_index: int,
    event_index: int,
    event_snapshot: TimelineEventSnapshot,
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
        Zero-based frame position in the timeline snapshot.
    event_index : int
        Zero-based event position across all frames in the match timeline.
    event_snapshot : TimelineEventSnapshot
        Timeline event snapshot from the provider.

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
            timestamp=event_snapshot.timestamp,
            real_timestamp=event_snapshot.real_timestamp,
            event_type=event_snapshot.event_type,
            participant_id=event_snapshot.participant_id,
            creator_id=event_snapshot.creator_id,
            killer_id=event_snapshot.killer_id,
            victim_id=event_snapshot.victim_id,
            assisting_participant_ids=event_snapshot.assisting_participant_ids,
            team_id=event_snapshot.team_id,
            item_id=event_snapshot.item_id,
            before_id=event_snapshot.before_id,
            after_id=event_snapshot.after_id,
            skill_slot=event_snapshot.skill_slot,
            level_up_type=event_snapshot.level_up_type,
            level=event_snapshot.level,
            monster_type=event_snapshot.monster_type,
            monster_sub_type=event_snapshot.monster_sub_type,
            building_type=event_snapshot.building_type,
            tower_type=event_snapshot.tower_type,
            lane_type=event_snapshot.lane_type,
            ward_type=event_snapshot.ward_type,
            kill_type=event_snapshot.kill_type,
            winning_team=event_snapshot.winning_team,
            position=event_snapshot.position,
            raw_payload=event_snapshot.to_storage(),
        )
    )


def _copy_objective_fields(time: PartidaTime, objectives: dict[str, Any]) -> None:
    """
    Copies team objective first/kill counters from snapshot storage into ORM columns.

    Parameters:
    ----------
    time : PartidaTime
        Team row being updated.
    objectives : dict[str, Any]
        Objective summary from a team snapshot.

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


def _objectives_to_storage(objectives: dict[str, TeamObjectiveSnapshot]) -> dict[str, Any]:
    """
    Converts typed team objectives into JSON storage dictionaries.

    Parameters:
    ----------
    objectives : dict[str, TeamObjectiveSnapshot]
        Objective snapshots keyed by objective name.

    Returns:
    -------
    dict[str, Any]
        JSON-compatible objective summaries keyed by objective name.
    """
    return {name: objective.to_storage() for name, objective in objectives.items()}


def _copy_snapshot_fields(target: Any, snapshot: Any, field_names: Any) -> None:
    """
    Copies selected snapshot attributes into same-named ORM attributes.

    Parameters:
    ----------
    target : Any
        ORM object receiving mapped values.
    snapshot : Any
        Typed snapshot object containing source attributes.
    field_names : Any
        Iterable of attribute names to copy.

    Returns:
    -------
    None
        The function mutates the supplied ORM object.
    """
    for field_name in field_names:
        setattr(target, field_name, getattr(snapshot, field_name))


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
    return datetime.fromtimestamp(value / 1000, UTC).replace(tzinfo=None)
