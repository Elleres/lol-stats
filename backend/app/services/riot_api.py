"""Cassiopeia-backed provider for Riot API data collection."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any, Callable, Protocol
from urllib.parse import quote

from app.services.riot_snapshots import (
    AccountSnapshot,
    CurrentGameParticipantSnapshot,
    CurrentGameSnapshot,
    MatchSnapshot,
    ParticipantSnapshot,
    SummonerSnapshot,
    TeamObjectiveSnapshot,
    TeamSnapshot,
    TimelineEventSnapshot,
    TimelineFrameSnapshot,
    TimelineParticipantFrameSnapshot,
    TimelineSnapshot,
    json_safe,
)
from app.settings import get_riot_api_key

PLATFORM_TO_REGIONAL_ROUTE = {
    "br1": "americas",
    "la1": "americas",
    "la2": "americas",
    "na1": "americas",
    "oc1": "sea",
    "eun1": "europe",
    "euw1": "europe",
    "tr1": "europe",
    "ru": "europe",
    "jp1": "asia",
    "kr": "asia",
    "ph2": "sea",
    "sg2": "sea",
    "th2": "sea",
    "tw2": "sea",
    "vn2": "sea",
}

PLATFORM_TO_CASS_REGION = {
    "br1": "BR",
    "la1": "LAN",
    "la2": "LAS",
    "na1": "NA",
    "oc1": "OCE",
    "eun1": "EUNE",
    "euw1": "EUW",
    "tr1": "TR",
    "ru": "RU",
    "jp1": "JP",
    "kr": "KR",
    "ph2": "PH",
    "sg2": "SG",
    "th2": "TH",
    "tw2": "TW",
    "vn2": "VN",
}

_CASSIOPEIA_CONFIGURED_API_KEY: str | None = None
_CHAMPION_NAMES_BY_REGION: dict[str, dict[int, str]] = {}


class RiotAPIError(RuntimeError):
    """Exception raised when Riot/Cassiopeia returns an unsuccessful response."""

    def __init__(self, status_code: int, message: str, payload: dict[str, Any] | None = None) -> None:
        """
        Stores Riot API response metadata in an exception object.

        Parameters:
        ----------
        status_code : int
            HTTP-like status code that should be returned by the API layer.
        message : str
            Human-readable error message safe to return to the client.
        payload : dict[str, Any] | None
            Parsed error metadata when available.

        Returns:
        -------
        None
            The constructor initializes the exception instance.
        """
        super().__init__(message)
        self.status_code = status_code
        self.payload = payload or {}


class RiotDataProvider(Protocol):
    """Interface consumed by services that ingest Riot data."""

    def get_account_by_riot_id(self, game_name: str, tag_line: str, platform_route: str) -> AccountSnapshot:
        """
        Fetches account data by Riot ID.

        Parameters:
        ----------
        game_name : str
            Riot ID game name.
        tag_line : str
            Riot ID tag line.
        platform_route : str
            Riot platform route, such as "br1", "na1", or "kr".

        Returns:
        -------
        AccountSnapshot
            Account snapshot containing at least the player's PUUID.
        """
        ...

    def get_summoner_by_puuid(self, puuid: str, platform_route: str) -> SummonerSnapshot:
        """
        Fetches summoner data by PUUID.

        Parameters:
        ----------
        puuid : str
            Globally unique Riot player identifier.
        platform_route : str
            Riot platform route, such as "br1", "na1", or "kr".

        Returns:
        -------
        SummonerSnapshot
            Summoner snapshot containing encrypted IDs, profile icon, and level.
        """
        ...

    def get_current_game_by_puuid(self, puuid: str, platform_route: str) -> CurrentGameSnapshot | None:
        """
        Fetches the active game for one PUUID when the player is currently in game.

        Parameters:
        ----------
        puuid : str
            Globally unique Riot player identifier.
        platform_route : str
            Riot platform route, such as "br1", "na1", or "kr".

        Returns:
        -------
        CurrentGameSnapshot | None
            Active game snapshot, or None when the player is not in game.
        """
        ...

    def get_match_ids_by_puuid(
        self,
        puuid: str,
        platform_route: str,
        start: int = 0,
        count: int = 20,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
    ) -> list[str]:
        """
        Fetches recent match IDs for one PUUID.

        Parameters:
        ----------
        puuid : str
            Globally unique Riot player identifier.
        platform_route : str
            Riot platform route, such as "br1", "na1", or "kr".
        start : int
            Zero-based pagination offset.
        count : int
            Maximum number of match IDs to return.
        start_time : datetime | None
            Optional lower time boundary for match-history pagination.
        end_time : datetime | None
            Optional upper time boundary for match-history pagination.

        Returns:
        -------
        list[str]
            Ordered list of Riot match IDs.
        """
        ...

    def get_match(self, match_id: str, platform_route: str) -> MatchSnapshot:
        """
        Fetches a full match snapshot by match ID.

        Parameters:
        ----------
        match_id : str
            Riot match identifier, such as "BR1_1234567890".
        platform_route : str
            Riot platform route, such as "br1", "na1", or "kr".

        Returns:
        -------
        MatchSnapshot
            Full match payload snapshot with metadata and info sections.
        """
        ...

    def get_match_timeline(self, match_id: str, platform_route: str) -> TimelineSnapshot:
        """
        Fetches a full match timeline snapshot by match ID.

        Parameters:
        ----------
        match_id : str
            Riot match identifier, such as "BR1_1234567890".
        platform_route : str
            Riot platform route, such as "br1", "na1", or "kr".

        Returns:
        -------
        TimelineSnapshot
            Timeline payload snapshot containing frames and events.
        """
        ...


class RiotAPIClient:
    """Cassiopeia-powered Riot API provider with app-compatible snapshots."""

    def __init__(self, api_key: str | None = None, timeout_seconds: int = 20, max_retries: int = 2) -> None:
        """
        Initializes the Cassiopeia-backed Riot API provider.

        Parameters:
        ----------
        api_key : str | None
            Riot API key. If omitted, RIOT_API_KEY is read from the environment.
        timeout_seconds : int
            Reserved timeout setting kept for backwards-compatible construction.
        max_retries : int
            Maximum retry count passed into Cassiopeia request handling settings.

        Returns:
        -------
        None
            The constructor stores provider configuration for future requests.
        """
        self.api_key = (api_key or get_riot_api_key() or "").strip()
        if not self.api_key:
            raise ValueError("RIOT_API_KEY is required to call Riot API.")
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries

    def get_account_by_riot_id(self, game_name: str, tag_line: str, platform_route: str) -> AccountSnapshot:
        """
        Fetches account data by Riot ID using Cassiopeia.

        Parameters:
        ----------
        game_name : str
            Riot ID game name, such as "Faker".
        tag_line : str
            Riot ID tag line, such as "KR1".
        platform_route : str
            Riot platform route, such as "br1", "na1", or "kr".

        Returns:
        -------
        AccountSnapshot
            Account snapshot containing at least the player's PUUID.
        """

        def operation(cass: Any) -> AccountSnapshot:
            return _account_snapshot_by_riot_id(cass, game_name, tag_line, platform_route)

        return self._call_cassiopeia(operation)

    def get_summoner_by_puuid(self, puuid: str, platform_route: str) -> SummonerSnapshot:
        """
        Fetches League summoner metadata by PUUID using Cassiopeia.

        Parameters:
        ----------
        puuid : str
            Globally unique Riot player identifier.
        platform_route : str
            Riot platform route, such as "br1", "na1", or "kr".

        Returns:
        -------
        SummonerSnapshot
            Summoner snapshot containing encrypted IDs, profile icon, and level.
        """

        def operation(cass: Any) -> SummonerSnapshot:
            summoner = _get_summoner(cass, puuid, platform_route)
            summoner_data = _cass_data(summoner, "SummonerData")
            profile_icon = _optional_attr(summoner, "profile_icon")
            return SummonerSnapshot(
                summoner_id=_first(_data_value(summoner_data, "id"), _optional_attr(summoner, "id")),
                account_id=_first(
                    _data_value(summoner_data, "accountId"),
                    _data_value(summoner_data, "account_id"),
                    _optional_attr(summoner, "account_id"),
                ),
                puuid=_first(_data_value(summoner_data, "puuid"), _optional_attr(summoner, "puuid"), puuid),
                profile_icon_id=_first(
                    _data_value(summoner_data, "profileIconId"),
                    _object_id(profile_icon),
                ),
                summoner_level=_first(_data_value(summoner_data, "summonerLevel"), _optional_attr(summoner, "level")),
            )

        return self._call_cassiopeia(operation)

    def get_current_game_by_puuid(self, puuid: str, platform_route: str) -> CurrentGameSnapshot | None:
        """
        Fetches the active game for one PUUID using Cassiopeia spectator data.

        Parameters:
        ----------
        puuid : str
            Globally unique Riot player identifier.
        platform_route : str
            Riot platform route, such as "br1", "na1", or "kr".

        Returns:
        -------
        CurrentGameSnapshot | None
            Active game snapshot when the player is in game, otherwise None.
        """

        def operation(cass: Any) -> CurrentGameSnapshot | None:
            return _get_current_game_snapshot(cass, puuid, platform_route)

        try:
            return self._call_cassiopeia(operation)
        except RiotAPIError as exc:
            if exc.status_code == 404:
                return None
            raise

    def get_match_ids_by_puuid(
        self,
        puuid: str,
        platform_route: str,
        start: int = 0,
        count: int = 20,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
    ) -> list[str]:
        """
        Fetches recent League match IDs for a PUUID using Cassiopeia match history.

        Parameters:
        ----------
        puuid : str
            Globally unique Riot player identifier.
        platform_route : str
            Riot platform route, such as "br1", "na1", or "kr".
        start : int
            Zero-based pagination offset.
        count : int
            Maximum number of match IDs to return.
        start_time : datetime | None
            Optional lower time boundary for match-history pagination.
        end_time : datetime | None
            Optional upper time boundary for match-history pagination.

        Returns:
        -------
        list[str]
            Ordered list of Riot match IDs.
        """

        def operation(cass: Any) -> list[str]:
            region = cass.Region(cass_region_for_platform(platform_route))
            cass_start_time = _cassiopeia_arrow(start_time)
            cass_end_time = _cassiopeia_arrow(end_time)
            match_history_factory = getattr(cass, "get_match_history", None)
            if callable(match_history_factory):
                match_history = match_history_factory(
                    continent=region.continent,
                    puuid=puuid,
                    start_time=cass_start_time,
                    end_time=cass_end_time,
                    start=start,
                    count=count,
                )
            else:
                match_history = cass.MatchHistory(
                    continent=region.continent,
                    puuid=puuid,
                    start_time=cass_start_time,
                    end_time=cass_end_time,
                    start=start,
                    count=count,
                )
            return [_match_identifier(match, platform_route) for match in list(match_history)]

        return self._call_cassiopeia(operation)

    def get_match(self, match_id: str, platform_route: str) -> MatchSnapshot:
        """
        Fetches a full League match snapshot by match ID using Cassiopeia.

        Parameters:
        ----------
        match_id : str
            Riot match identifier, such as "BR1_1234567890".
        platform_route : str
            Riot platform route, such as "br1", "na1", or "kr".

        Returns:
        -------
        MatchSnapshot
            Full match snapshot with metadata and info sections.
        """

        def operation(cass: Any) -> MatchSnapshot:
            match = _get_match(cass, match_id, platform_route)
            return _match_to_snapshot(match, match_id, platform_route)

        return self._call_cassiopeia(operation)

    def get_match_timeline(self, match_id: str, platform_route: str) -> TimelineSnapshot:
        """
        Fetches a League match timeline snapshot by match ID using Cassiopeia.

        Parameters:
        ----------
        match_id : str
            Riot match identifier, such as "BR1_1234567890".
        platform_route : str
            Riot platform route, such as "br1", "na1", or "kr".

        Returns:
        -------
        TimelineSnapshot
            Full timeline snapshot containing frames and events.
        """

        def operation(cass: Any) -> TimelineSnapshot:
            from cassiopeia.core.match import Timeline

            platform, cass_match_id = _split_match_id(match_id, platform_route)
            timeline = Timeline(id=cass_match_id, platform=platform)
            return _timeline_to_snapshot(timeline, match_id)

        return self._call_cassiopeia(operation)

    def _call_cassiopeia(self, operation: Callable[[Any], Any]) -> Any:
        """
        Executes a Cassiopeia operation and normalizes provider errors.

        Parameters:
        ----------
        operation : Callable[[Any], Any]
            Function that receives the configured Cassiopeia module and returns data.

        Returns:
        -------
        Any
            The operation result when Cassiopeia succeeds.
        """
        try:
            cass = _configured_cassiopeia(self.api_key, self.max_retries)
            return operation(cass)
        except RiotAPIError:
            raise
        except ImportError as exc:
            raise RiotAPIError(
                500,
                "Cassiopeia is not installed. Install backend dependencies before syncing Riot data.",
            ) from exc
        except Exception as exc:
            raise _cassiopeia_error(exc, self.api_key) from exc


def regional_route_for_platform(platform_route: str) -> str:
    """
    Maps a Riot platform route to the matching regional route.

    Parameters:
    ----------
    platform_route : str
        Riot platform route, such as "br1", "na1", "euw1", or "kr".

    Returns:
    -------
    str
        Riot regional route required by account and match routing.
    """
    normalized = platform_route.lower()
    if normalized not in PLATFORM_TO_REGIONAL_ROUTE:
        raise ValueError(f"Unsupported Riot platform route: {platform_route}")
    return PLATFORM_TO_REGIONAL_ROUTE[normalized]


def cass_region_for_platform(platform_route: str) -> str:
    """
    Maps a Riot platform route to the string region expected by Cassiopeia.

    Parameters:
    ----------
    platform_route : str
        Riot platform route, such as "br1", "na1", "euw1", or "kr".

    Returns:
    -------
    str
        Cassiopeia region string, such as "BR", "NA", "EUW", or "KR".
    """
    normalized = platform_route.lower()
    if normalized not in PLATFORM_TO_CASS_REGION:
        raise ValueError(f"Unsupported Riot platform route: {platform_route}")
    return PLATFORM_TO_CASS_REGION[normalized]


def _cassiopeia_arrow(value: datetime | None) -> Any:
    """
    Converts a Python datetime into the Arrow value Cassiopeia expects.

    Parameters:
    ----------
    value : datetime | None
        Optional datetime boundary for match-history filtering.

    Returns:
    -------
    Any
        Arrow datetime object, or None when no boundary was supplied.
    """
    if value is None:
        return None

    import arrow

    normalized = value if value.tzinfo else value.replace(tzinfo=UTC)
    return arrow.get(normalized)


def _configured_cassiopeia(api_key: str, max_retries: int) -> Any:
    """
    Imports and configures Cassiopeia for the current API key.

    Parameters:
    ----------
    api_key : str
        Riot API key used by Cassiopeia.
    max_retries : int
        Maximum retry attempts for Cassiopeia request handling.

    Returns:
    -------
    Any
        Imported and configured Cassiopeia module.
    """
    global _CASSIOPEIA_CONFIGURED_API_KEY

    import cassiopeia as cass

    if _CASSIOPEIA_CONFIGURED_API_KEY == api_key:
        return cass

    settings = {
        "global": {
            "default_region": None,
            "version_from_match": "latest",
        },
        "pipeline": {
            "Cache": {},
            "DDragon": {},
            "RiotAPI": {
                "api_key": "RIOT_API_KEY",
                "limiting_share": 1.0,
                "request_error_handling": {
                    "400": {"strategy": "throw"},
                    "401": {"strategy": "throw"},
                    "404": {"strategy": "throw"},
                    "403": {"strategy": "throw"},
                    "429": {
                        "service": {
                            "strategy": "exponential_backoff",
                            "initial_backoff": 1.0,
                            "backoff_factor": 2.0,
                            "max_attempts": max(max_retries, 1),
                        },
                        "method": {"strategy": "retry_from_headers", "max_attempts": max(max_retries, 1)},
                        "application": {"strategy": "retry_from_headers", "max_attempts": max(max_retries, 1)},
                    },
                    "500": {
                        "strategy": "exponential_backoff",
                        "initial_backoff": 1.0,
                        "backoff_factor": 2.0,
                        "max_attempts": max(max_retries, 1),
                    },
                    "503": {
                        "strategy": "exponential_backoff",
                        "initial_backoff": 1.0,
                        "backoff_factor": 2.0,
                        "max_attempts": max(max_retries, 1),
                    },
                    "timeout": {"strategy": "throw"},
                },
            },
        },
        "logging": {
            "print_calls": False,
            "print_riot_api_key": False,
            "default": "WARNING",
            "core": "WARNING",
        },
    }
    cass.apply_settings(settings)
    cass.set_riot_api_key(api_key)
    _CASSIOPEIA_CONFIGURED_API_KEY = api_key
    return cass


def _get_summoner(cass: Any, puuid: str, platform_route: str) -> Any:
    """
    Creates or fetches a Cassiopeia Summoner for the supplied PUUID.

    Parameters:
    ----------
    cass : Any
        Imported Cassiopeia module.
    puuid : str
        Globally unique Riot player identifier.
    platform_route : str
        Riot platform route, such as "br1", "na1", or "kr".

    Returns:
    -------
    Any
        Cassiopeia Summoner object.
    """
    region = cass_region_for_platform(platform_route)
    summoner_factory = getattr(cass, "get_summoner", None)
    if callable(summoner_factory):
        return summoner_factory(puuid=puuid, region=region)
    return cass.Summoner(puuid=puuid, region=region)


def _account_snapshot_by_riot_id(cass: Any, game_name: str, tag_line: str, platform_route: str) -> AccountSnapshot:
    """
    Fetches an Account-V1 snapshot through Cassiopeia's configured RiotAPI store.

    Parameters:
    ----------
    cass : Any
        Imported and configured Cassiopeia module.
    game_name : str
        Riot ID game name.
    tag_line : str
        Riot ID tag line.
    platform_route : str
        Riot platform route, such as "br1", "na1", or "kr".

    Returns:
    -------
    AccountSnapshot
        Account snapshot containing the player's PUUID and Riot ID fields.
    """
    from cassiopeia.dto.account import AccountDto
    from cassiopeia.data import Continent

    account_api = _riot_api_source_for_dto(cass, AccountDto)
    platform = cass.Platform(platform_route.upper())
    continent = platform.continent
    if continent == Continent.sea:
        continent = Continent.asia

    endpoint = "accounts/name"
    encoded_game_name = quote(game_name, safe="")
    encoded_tag_line = quote(tag_line, safe="")
    url = (
        f"https://{continent.value.lower()}.api.riotgames.com"
        f"/riot/account/v1/accounts/by-riot-id/{encoded_game_name}/{encoded_tag_line}"
    )
    app_limiter, method_limiter = account_api._get_rate_limiter(platform, endpoint)
    response = account_api._get(url, {}, app_limiter=app_limiter, method_limiter=method_limiter)
    payload = json.loads(response) if isinstance(response, str) else response
    if not isinstance(payload, dict):
        raise RiotAPIError(502, "Cassiopeia Account-V1 response was not a JSON object.")

    puuid = payload.get("puuid")
    if puuid is None:
        raise RiotAPIError(502, "Cassiopeia Account-V1 response did not include account PUUID.")
    return AccountSnapshot(
        puuid=puuid,
        game_name=payload.get("gameName", game_name),
        tag_line=payload.get("tagLine", tag_line),
    )


def _riot_api_source_for_dto(cass: Any, dto_type: type[Any]) -> Any:
    """
    Retrieves Cassiopeia's configured RiotAPI source for one DTO type.

    Parameters:
    ----------
    cass : Any
        Imported and configured Cassiopeia module.
    dto_type : type[Any]
        Cassiopeia DTO class handled by the desired RiotAPI source.

    Returns:
    -------
    Any
        Configured Cassiopeia RiotAPI source instance.
    """
    pipeline = cass._get_pipeline()
    for source, _dependencies in getattr(pipeline, "_sources", []):
        if source.__class__.__name__ != "RiotAPI":
            continue
        candidates = getattr(source, "_sources", {}).get(dto_type) or []
        if candidates:
            return candidates[0]
    raise RiotAPIError(500, f"Cassiopeia RiotAPI source is not configured for {dto_type.__name__}.")


def _get_match(cass: Any, match_id: str, platform_route: str) -> Any:
    """
    Creates a Cassiopeia Match object and triggers full match loading.

    Parameters:
    ----------
    cass : Any
        Imported Cassiopeia module.
    match_id : str
        Riot match identifier, such as "BR1_1234567890".
    platform_route : str
        Riot platform route, such as "br1", "na1", or "kr".

    Returns:
    -------
    Any
        Loaded Cassiopeia Match object.
    """
    platform, cass_match_id = _split_match_id(match_id, platform_route)
    match = cass.Match(id=cass_match_id, platform=platform)
    list(match.participants)
    list(match.teams)
    return match


def _get_current_game_snapshot(cass: Any, puuid: str, platform_route: str) -> CurrentGameSnapshot:
    """
    Fetches active-game data through Cassiopeia's RiotAPI source without cache writes.

    Parameters:
    ----------
    cass : Any
        Imported and configured Cassiopeia module.
    puuid : str
        Globally unique Riot player identifier.
    platform_route : str
        Riot platform route, such as "br1", "na1", or "kr".

    Returns:
    -------
    CurrentGameSnapshot
        Active-game snapshot returned by Spectator-V5.
    """
    from cassiopeia.dto.spectator import CurrentGameInfoDto

    spectator_api = _riot_api_source_for_dto(cass, CurrentGameInfoDto)
    platform = cass.Platform(platform_route.upper())
    payload = spectator_api.get(CurrentGameInfoDto, {"platform": platform, "summoner.puuid": puuid})
    champion_names_by_id = _champion_names_by_id(cass, platform_route)
    return _current_game_payload_to_snapshot(payload, champion_names_by_id)


def _current_game_payload_to_snapshot(
    payload: dict[str, Any],
    champion_names_by_id: dict[int, str] | None = None,
) -> CurrentGameSnapshot:
    """
    Converts a Spectator-V5 current-game payload into an active-game snapshot.

    Parameters:
    ----------
    payload : dict[str, Any]
        CurrentGameInfoDto or JSON-compatible Spectator-V5 payload.
    champion_names_by_id : dict[int, str] | None
        Optional champion lookup keyed by Riot champion ID.

    Returns:
    -------
    CurrentGameSnapshot
        Active-game snapshot suitable for API responses and bot notifications.
    """
    observers = payload.get("observers") or {}
    champion_names = champion_names_by_id or {}
    return CurrentGameSnapshot(
        game_id=_safe_int(payload.get("gameId")),
        platform_id=payload.get("platformId"),
        game_mode=payload.get("gameMode"),
        game_type=payload.get("gameType"),
        map_id=_safe_int(payload.get("mapId")),
        queue_id=_safe_int(payload.get("gameQueueConfigId")),
        game_start_timestamp_ms=_safe_int(payload.get("gameStartTime")),
        game_length_seconds=_safe_int(payload.get("gameLength")),
        observer_key=observers.get("encryptionKey"),
        participants=[
            _current_participant_payload_to_snapshot(participant, champion_names)
            for participant in payload.get("participants", [])
            if isinstance(participant, dict)
        ],
    )


def _current_participant_payload_to_snapshot(
    payload: dict[str, Any],
    champion_names_by_id: dict[int, str] | None = None,
) -> CurrentGameParticipantSnapshot:
    """
    Converts one Spectator-V5 participant payload into a typed snapshot.

    Parameters:
    ----------
    payload : dict[str, Any]
        Spectator-V5 participant payload.
    champion_names_by_id : dict[int, str] | None
        Optional champion lookup keyed by Riot champion ID.

    Returns:
    -------
    CurrentGameParticipantSnapshot
        Active-game participant snapshot.
    """
    riot_game_name, riot_tagline = _split_riot_id(payload.get("riotId"))
    champion_id = _safe_int(payload.get("championId"))
    champion_name = (champion_names_by_id or {}).get(champion_id) if champion_id is not None else None
    return CurrentGameParticipantSnapshot(
        puuid=payload.get("puuid"),
        summoner_id=payload.get("summonerId"),
        summoner_name=payload.get("summonerName"),
        riot_id_game_name=riot_game_name,
        riot_id_tagline=riot_tagline,
        team_id=_safe_int(payload.get("teamId")),
        team_position=_match_lane_value(_first(payload.get("teamPosition"), payload.get("team_position"))),
        individual_position=_match_lane_value(_first(payload.get("individualPosition"), payload.get("individual_position"))),
        lane=_match_lane_value(payload.get("lane")),
        role=_string_value(payload.get("role")),
        champion_id=champion_id,
        champion_name=champion_name,
        summoner1_id=_safe_int(payload.get("spell1Id")),
        summoner2_id=_safe_int(payload.get("spell2Id")),
        is_bot=_first(payload.get("bot"), payload.get("isBot")),
    )


def _champion_names_by_id(cass: Any, platform_route: str) -> dict[int, str]:
    """
    Loads Data Dragon champion names for active-game participant display.

    Parameters:
    ----------
    cass : Any
        Imported and configured Cassiopeia module.
    platform_route : str
        Riot platform route used to choose the Cassiopeia static-data region.

    Returns:
    -------
    dict[int, str]
        Mapping of Riot champion ID to display name. Returns an empty mapping
        when static data cannot be loaded so live-game checks still complete.
    """
    region = cass_region_for_platform(platform_route)
    cached_names = _CHAMPION_NAMES_BY_REGION.get(region)
    if cached_names is not None:
        return cached_names

    try:
        champions = cass.get_champions(region=region)
        champion_names: dict[int, str] = {}
        for champion in champions:
            champion_id = _safe_int(_object_id(champion))
            champion_name = _object_name(champion)
            if champion_id is not None and champion_name:
                champion_names[champion_id] = champion_name
    except Exception:
        return {}

    if champion_names:
        _CHAMPION_NAMES_BY_REGION[region] = champion_names
    return champion_names


def _current_match_to_snapshot(current_match: Any) -> CurrentGameSnapshot:
    """
    Converts a Cassiopeia CurrentMatch object into an active-game snapshot.

    Parameters:
    ----------
    current_match : Any
        Cassiopeia CurrentMatch object.

    Returns:
    -------
    CurrentGameSnapshot
        Active-game snapshot suitable for API responses and bot notifications.
    """
    current_data = _cass_data(current_match, "CurrentGameInfoData")
    participants = list(_optional_attr(current_match, "participants", default=[]))
    return CurrentGameSnapshot(
        game_id=_safe_int(_first(_data_value(current_data, "id"), _optional_attr(current_match, "id"))),
        platform_id=_platform_code(_first(_data_value(current_data, "platform"), _optional_attr(current_match, "platform"))),
        game_mode=_string_value(_first(_data_value(current_data, "mode"), _optional_attr(current_match, "mode"))),
        game_type=_string_value(_first(_data_value(current_data, "type"), _optional_attr(current_match, "type"))),
        map_id=_first(_data_value(current_data, "map"), _object_id(_optional_attr(current_match, "map"))),
        queue_id=_queue_id(_first(_data_value(current_data, "queue"), _optional_attr(current_match, "queue"))),
        game_start_timestamp_ms=_to_millis(
            _first(_data_value(current_data, "creation"), _optional_attr(current_match, "creation"))
        ),
        game_length_seconds=_to_seconds(
            _first(_data_value(current_data, "duration"), _optional_attr(current_match, "duration"))
        ),
        observer_key=_first(_data_value(current_data, "observerEncryptionKey"), _optional_attr(current_match, "observer_key")),
        participants=[_current_participant_to_snapshot(participant) for participant in participants],
    )


def _current_participant_to_snapshot(participant: Any) -> CurrentGameParticipantSnapshot:
    """
    Converts a Cassiopeia active-game participant into a typed snapshot.

    Parameters:
    ----------
    participant : Any
        Cassiopeia spectator Participant object.

    Returns:
    -------
    CurrentGameParticipantSnapshot
        Active-game participant snapshot.
    """
    participant_data = _cass_data(participant, "CurrentGameParticipantData")
    champion = _optional_attr(participant, "champion")
    side = _first(_data_value(participant_data, "side"), _optional_attr(participant, "side"))
    riot_id = _raw_data_value(participant_data, "riot_id", "riotId")
    riot_game_name, riot_tagline = _split_riot_id(riot_id)
    return CurrentGameParticipantSnapshot(
        puuid=_raw_data_value(participant_data, "puuid"),
        summoner_id=_raw_data_value(participant_data, "summoner_id", "summonerId"),
        summoner_name=_raw_data_value(participant_data, "summoner_name", "summonerName"),
        riot_id_game_name=_first(_raw_data_value(participant_data, "riot_id_game_name", "riotIdGameName"), riot_game_name),
        riot_id_tagline=_first(_raw_data_value(participant_data, "riot_id_tagline", "riotIdTagline"), riot_tagline),
        team_id=_side_to_team_id(side),
        team_position=_match_lane_value(
            _first(_raw_data_value(participant_data, "team_position", "teamPosition"), _optional_attr(participant, "team_position"))
        ),
        individual_position=_match_lane_value(
            _first(
                _raw_data_value(participant_data, "individual_position", "individualPosition"),
                _optional_attr(participant, "individual_position"),
            )
        ),
        lane=_match_lane_value(_first(_raw_data_value(participant_data, "lane"), _optional_attr(participant, "lane"))),
        role=_string_value(_first(_raw_data_value(participant_data, "role"), _optional_attr(participant, "role"))),
        champion_id=_first(_raw_data_value(participant_data, "champion_id", "championId"), _object_id(champion)),
        champion_name=_object_name(champion),
        summoner1_id=_first(
            _raw_data_value(participant_data, "summoner_spell_d_id", "summonerSpellDId"),
            _object_id(_optional_attr(participant, "summoner_spell_d")),
        ),
        summoner2_id=_first(
            _raw_data_value(participant_data, "summoner_spell_f_id", "summonerSpellFId"),
            _object_id(_optional_attr(participant, "summoner_spell_f")),
        ),
        is_bot=_first(_raw_data_value(participant_data, "is_bot", "isBot"), _optional_attr(participant, "is_bot")),
    )


def _match_to_snapshot(match: Any, match_id: str, platform_route: str) -> MatchSnapshot:
    """
    Converts a Cassiopeia Match object into the app's typed match snapshot.

    Parameters:
    ----------
    match : Any
        Cassiopeia Match object.
    match_id : str
        Riot match identifier used by the local database.
    platform_route : str
        Riot platform route, such as "br1", "na1", or "kr".

    Returns:
    -------
    MatchSnapshot
        Match snapshot compatible with the persistence service.
    """
    match_data = _cass_data(match, "MatchData")
    participants = list(_optional_attr(match, "participants", default=[]))
    teams = list(_optional_attr(match, "teams", default=[]))
    platform_id = _platform_code(
        _first(
            _data_value(match_data, "platform"),
            _optional_attr(match, "platform"),
            platform_route.upper(),
        )
    )
    game_id = _safe_int(_first(_data_value(match_data, "id"), _numeric_match_id(match_id)))
    participant_snapshots = [_participant_to_snapshot(participant) for participant in participants]
    return MatchSnapshot(
        data_version=_first(_data_value(match_data, "dataVersion"), "2"),
        match_id=match_id,
        platform_id=platform_id,
        game_id=game_id,
        game_name=_data_value(match_data, "name"),
        game_version=_first(_data_value(match_data, "version"), _optional_attr(match, "version")),
        map_id=_first(_data_value(match_data, "mapId"), _object_id(_optional_attr(match, "map"))),
        queue_id=_queue_id(_first(_data_value(match_data, "queue"), _optional_attr(match, "queue"))),
        game_mode=_string_value(_first(_data_value(match_data, "mode"), _optional_attr(match, "mode"))),
        game_type=_string_value(_first(_data_value(match_data, "type"), _optional_attr(match, "game_type"))),
        game_creation_ms=_to_millis(_first(_data_value(match_data, "creation"), _optional_attr(match, "creation"))),
        game_start_timestamp_ms=_to_millis(_first(_data_value(match_data, "start"), _optional_attr(match, "start"))),
        game_end_timestamp_ms=_to_millis(_data_value(match_data, "gameEndTimestamp")),
        game_duration_seconds=_to_seconds(_first(_data_value(match_data, "duration"), _optional_attr(match, "duration"))),
        end_of_game_result=_data_value(match_data, "endOfGameResult"),
        tournament_code=_data_value(match_data, "tournamentCode"),
        participants=participant_snapshots,
        teams=[_team_to_snapshot(team) for team in teams],
    )


def _participant_to_snapshot(participant: Any) -> ParticipantSnapshot:
    """
    Converts a Cassiopeia participant object into a typed participant snapshot.

    Parameters:
    ----------
    participant : Any
        Cassiopeia Participant object.

    Returns:
    -------
    ParticipantSnapshot
        Participant snapshot compatible with existing ORM field mapping.
    """
    participant_data = _cass_data(participant, "ParticipantData")
    stats = _optional_attr(participant, "stats")
    stats_data = _first(_cass_data(stats, "ParticipantStatsData"), _data_value(participant_data, "stats"))
    champion = _optional_attr(participant, "champion")
    side = _first(_data_value(participant_data, "side"), _optional_attr(participant, "side"))
    perks = _participant_perks(participant_data)

    snapshot_values = {
        "participant_id": _first(_data_value(participant_data, "participantId"), _optional_attr(participant, "id")),
        "puuid": _data_value(participant_data, "puuid"),
        "riot_id_game_name": _first(
            _data_value(participant_data, "riotIdGameName"),
            _data_value(participant_data, "riotIdName"),
        ),
        "riot_id_tagline": _first(
            _data_value(participant_data, "riotIdTagline"),
            _data_value(participant_data, "riotIdTagLine"),
        ),
        "summoner_name": _first(_data_value(participant_data, "summonerName"), _optional_attr(participant, "summoner_name")),
        "summoner_id": _data_value(participant_data, "summonerId"),
        "team_id": _side_to_team_id(side),
        "team_position": _match_lane_value(_first(_data_value(participant_data, "teamPosition"), _optional_attr(participant, "team_position"))),
        "individual_position": _match_lane_value(
            _first(_data_value(participant_data, "individualPosition"), _optional_attr(participant, "individual_position"))
        ),
        "lane": _match_lane_value(_first(_data_value(stats_data, "lane"), _optional_attr(participant, "lane"))),
        "role": _string_value(_first(_data_value(stats_data, "role"), _optional_attr(participant, "role"))),
        "champion_id": _first(_data_value(participant_data, "championId"), _object_id(champion)),
        "champion_name": _first(_data_value(participant_data, "championName"), _object_name(champion)),
        "champion_level": _first(_data_value(stats_data, "champLevel"), _optional_attr(stats, "level")),
        "summoner1_id": _data_value(participant_data, "summonerSpellDId"),
        "summoner2_id": _data_value(participant_data, "summonerSpellFId"),
        "perks": perks,
        "challenges": _data_value(stats_data, "challenges"),
        "missions": _data_value(stats_data, "missions"),
    }

    stats_fields = {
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
    }
    for snapshot_field, data_key in stats_fields.items():
        snapshot_values[snapshot_field] = _data_value(stats_data, data_key)

    return ParticipantSnapshot(**snapshot_values)


def _team_to_snapshot(team: Any) -> TeamSnapshot:
    """
    Converts a Cassiopeia team object into a typed team snapshot.

    Parameters:
    ----------
    team : Any
        Cassiopeia Team object.

    Returns:
    -------
    TeamSnapshot
        Team snapshot compatible with existing ORM field mapping.
    """
    team_data = _cass_data(team, "TeamData")
    side = _first(_data_value(team_data, "side"), _optional_attr(team, "side"))
    objectives = _objectives_to_payload(_data_value(team_data, "objectives"))
    return TeamSnapshot(
        team_id=_side_to_team_id(side),
        win=_first(_data_value(team_data, "isWinner"), _optional_attr(team, "win")),
        bans=_bans_to_payload(_data_value(team_data, "bans")),
        objectives=objectives,
    )


def _timeline_to_snapshot(timeline: Any, match_id: str) -> TimelineSnapshot:
    """
    Converts a Cassiopeia Timeline object into the app's typed timeline snapshot.

    Parameters:
    ----------
    timeline : Any
        Cassiopeia Timeline object.
    match_id : str
        Riot match identifier used by the local database.

    Returns:
    -------
    TimelineSnapshot
        Timeline snapshot compatible with the existing persistence service.
    """
    timeline_data = _cass_data(timeline, "TimelineData")
    frames = list(_optional_attr(timeline, "frames", default=[]))
    return TimelineSnapshot(
        data_version=_first(_data_value(timeline_data, "dataVersion"), "2"),
        match_id=match_id,
        frame_interval=_first(
            _data_value(timeline_data, "frame_interval"),
            _data_value(timeline_data, "frameInterval"),
            _optional_attr(timeline, "frame_interval"),
        ),
        frames=[_frame_to_snapshot(frame) for frame in frames],
    )


def _frame_to_snapshot(frame: Any) -> TimelineFrameSnapshot:
    """
    Converts a Cassiopeia timeline frame into a typed frame snapshot.

    Parameters:
    ----------
    frame : Any
        Cassiopeia Frame object.

    Returns:
    -------
    TimelineFrameSnapshot
        Frame snapshot containing participant snapshots and events.
    """
    frame_data = _core_data(frame, "FrameData")
    participant_frames = _first(_data_value(frame_data, "participantFrames"), _optional_attr(frame, "participant_frames", default={}))
    events = _first(_data_value(frame_data, "events"), _optional_attr(frame, "events", default=[]))
    return TimelineFrameSnapshot(
        timestamp=_to_millis(_first(_data_value(frame_data, "timestamp"), _optional_attr(frame, "timestamp"))),
        participant_frames=[
            _participant_frame_to_snapshot(participant_frame, participant_id)
            for participant_id, participant_frame in dict(participant_frames).items()
        ],
        events=[_event_to_snapshot(event) for event in list(events)],
    )


def _participant_frame_to_snapshot(participant_frame: Any, participant_id: Any) -> TimelineParticipantFrameSnapshot:
    """
    Converts a Cassiopeia participant frame into a typed timeline snapshot.

    Parameters:
    ----------
    participant_frame : Any
        Cassiopeia ParticipantFrame object or data object.
    participant_id : Any
        Participant ID from the source frame dictionary.

    Returns:
    -------
    TimelineParticipantFrameSnapshot
        Participant frame snapshot compatible with existing ORM field mapping.
    """
    frame_data = _core_data(participant_frame, "ParticipantFrameData")
    return TimelineParticipantFrameSnapshot(
        participant_id=_first(_data_value(frame_data, "participantId"), _optional_attr(participant_frame, "participant_id"), participant_id),
        current_gold=_first(_data_value(frame_data, "currentGold"), _optional_attr(participant_frame, "current_gold")),
        total_gold=_first(_data_value(frame_data, "goldEarned"), _optional_attr(participant_frame, "gold_earned")),
        level=_first(_data_value(frame_data, "level"), _optional_attr(participant_frame, "level")),
        xp=_first(_data_value(frame_data, "experience"), _optional_attr(participant_frame, "experience")),
        minions_killed=_first(_data_value(frame_data, "creepScore"), _optional_attr(participant_frame, "creep_score")),
        jungle_minions_killed=_first(
            _data_value(frame_data, "neutralMinionsKilled"),
            _optional_attr(participant_frame, "neutral_minions_killed"),
        ),
        position=_position_to_payload(_first(_data_value(frame_data, "position"), _optional_attr(participant_frame, "position"))),
        damage_stats=_data_value(frame_data, "damageStats"),
    )


def _event_to_snapshot(event: Any) -> TimelineEventSnapshot:
    """
    Converts a Cassiopeia event into a typed event snapshot.

    Parameters:
    ----------
    event : Any
        Cassiopeia Event object or data object.

    Returns:
    -------
    TimelineEventSnapshot
        Timeline event snapshot compatible with existing ORM field mapping.
    """
    event_data = _core_data(event, "EventData")
    side = _first(_data_value(event_data, "side"), _optional_attr(event, "side"))
    return TimelineEventSnapshot(
        timestamp=_to_millis(_first(_data_value(event_data, "timestamp"), _optional_attr(event, "timestamp"))),
        real_timestamp=_data_value(event_data, "realTimestamp"),
        event_type=_first(_data_value(event_data, "type"), _optional_attr(event, "type")),
        participant_id=_first(_data_value(event_data, "participantId"), _optional_attr(event, "participant_id")),
        creator_id=_first(_data_value(event_data, "creatorId"), _optional_attr(event, "creator_id")),
        killer_id=_first(_data_value(event_data, "killerId"), _optional_attr(event, "killer_id")),
        victim_id=_first(_data_value(event_data, "victimId"), _optional_attr(event, "victim_id")),
        assisting_participant_ids=_first(
            _data_value(event_data, "assistingParticipants"),
            _data_value(event_data, "assistingParticipantIds"),
            _optional_attr(event, "assisting_participants"),
        ),
        team_id=_side_to_team_id(side),
        item_id=_first(_data_value(event_data, "itemId"), _optional_attr(event, "item_id")),
        before_id=_first(_data_value(event_data, "beforeId"), _optional_attr(event, "before_id")),
        after_id=_first(_data_value(event_data, "afterId"), _optional_attr(event, "after_id")),
        skill_slot=_first(_data_value(event_data, "skill"), _optional_attr(event, "skill")),
        level_up_type=_first(_data_value(event_data, "levelUpType"), _optional_attr(event, "level_up_type")),
        level=_data_value(event_data, "level"),
        monster_type=_first(_data_value(event_data, "monsterType"), _optional_attr(event, "monster_type")),
        monster_sub_type=_first(_data_value(event_data, "monsterSubType"), _optional_attr(event, "monster_sub_type")),
        building_type=_first(_data_value(event_data, "buildingType"), _optional_attr(event, "building_type")),
        tower_type=_first(_data_value(event_data, "towerType"), _optional_attr(event, "tower_type")),
        lane_type=_first(_data_value(event_data, "laneType"), _optional_attr(event, "lane_type")),
        ward_type=_first(_data_value(event_data, "wardType"), _optional_attr(event, "ward_type")),
        kill_type=_data_value(event_data, "killType"),
        winning_team=_data_value(event_data, "winningTeam"),
        position=_position_to_payload(_first(_data_value(event_data, "position"), _optional_attr(event, "position"))),
    )


def _cassiopeia_error(exc: Exception, api_key: str) -> RiotAPIError:
    """
    Converts a Cassiopeia exception into the app-level RiotAPIError.

    Parameters:
    ----------
    exc : Exception
        Exception raised by Cassiopeia or its data pipeline.
    api_key : str
        Current Riot API key, used only for sanitizing accidental echoes.

    Returns:
    -------
    RiotAPIError
        Normalized exception containing an HTTP-like status code.
    """
    class_name = exc.__class__.__name__
    lowered = f"{class_name} {str(exc)}".lower()
    status_code = _status_code_from_exception(exc, lowered)
    message = str(exc) or class_name
    if status_code == 401:
        message = "Riot API rejected RIOT_API_KEY (401 Unauthorized). Update backend/.env with an active RGAPI key and restart the backend."
    if api_key:
        message = message.replace(api_key, "[redacted]")
    payload = {
        "status": {
            "status_code": status_code,
            "message": message,
        },
        "provider": "cassiopeia",
        "error_type": class_name,
    }
    return RiotAPIError(status_code, message, payload)


def _status_code_from_exception(exc: Exception, lowered_message: str) -> int:
    """
    Determines an HTTP-like status code for a provider exception.

    Parameters:
    ----------
    exc : Exception
        Exception raised by Cassiopeia or its data pipeline.
    lowered_message : str
        Lower-case exception class and message text.

    Returns:
    -------
    int
        Status code suitable for FastAPI HTTPException responses.
    """
    explicit_status = _safe_int(_first(getattr(exc, "status_code", None), getattr(exc, "code", None)))
    if explicit_status:
        return explicit_status
    if "bad request" in lowered_message or "apirequesterror" in lowered_message or "400" in lowered_message:
        return 400
    if "unauthor" in lowered_message or "401" in lowered_message:
        return 401
    if "notfound" in lowered_message or "not found" in lowered_message or "404" in lowered_message:
        return 404
    if "forbidden" in lowered_message or "403" in lowered_message:
        return 403
    if "rate" in lowered_message or "429" in lowered_message:
        return 429
    if "timeout" in lowered_message:
        return 504
    return 502


def _split_match_id(match_id: str, platform_route: str) -> tuple[str, str | int]:
    """
    Splits a Riot match ID into Cassiopeia platform and ID components.

    Parameters:
    ----------
    match_id : str
        Riot match identifier, such as "BR1_1234567890".
    platform_route : str
        Riot platform route used as fallback when the match ID lacks a prefix.

    Returns:
    -------
    tuple[str, str | int]
        Platform code and Cassiopeia match ID component.
    """
    if "_" not in match_id:
        return platform_route.upper(), match_id
    platform, numeric_id = match_id.split("_", 1)
    return platform.upper(), _safe_int(numeric_id) or numeric_id


def _match_identifier(match: Any, platform_route: str) -> str:
    """
    Converts a Cassiopeia match history item into a Riot match ID string.

    Parameters:
    ----------
    match : Any
        Cassiopeia Match object, match reference, or raw identifier.
    platform_route : str
        Riot platform route used as fallback prefix.

    Returns:
    -------
    str
        Riot match identifier, such as "BR1_1234567890".
    """
    if isinstance(match, str):
        return match
    platform = _platform_code(_first(_optional_attr(match, "platform"), platform_route.upper()))
    identifier = _optional_attr(match, "id", default=match)
    identifier_text = str(identifier)
    if "_" in identifier_text:
        return identifier_text
    return f"{platform}_{identifier_text}"


def _numeric_match_id(match_id: str) -> int | None:
    """
    Extracts the numeric component from a Riot match ID when present.

    Parameters:
    ----------
    match_id : str
        Riot match identifier.

    Returns:
    -------
    int | None
        Numeric match ID component when conversion succeeds.
    """
    if "_" not in match_id:
        return _safe_int(match_id)
    return _safe_int(match_id.split("_", 1)[1])


def _cass_data(obj: Any, data_type_name: str) -> Any:
    """
    Finds a Cassiopeia internal data object by class name.

    Parameters:
    ----------
    obj : Any
        Cassiopeia object that may contain an internal _data dictionary.
    data_type_name : str
        Expected internal data class name, such as "MatchData".

    Returns:
    -------
    Any
        Matching internal data object, or None when absent.
    """
    if obj is None:
        return None
    data = getattr(obj, "_data", None)
    if not data:
        return None
    values = data.values() if hasattr(data, "values") else []
    for value in values:
        if value.__class__.__name__ == data_type_name:
            return value
    return None


def _core_data(obj: Any, data_type_name: str) -> Any:
    """
    Returns an object itself when it is already a Cassiopeia data object.

    Parameters:
    ----------
    obj : Any
        Cassiopeia object or internal data object.
    data_type_name : str
        Expected internal data class name.

    Returns:
    -------
    Any
        Matching internal data object, or None when absent.
    """
    if obj is not None and obj.__class__.__name__ == data_type_name:
        return obj
    return _cass_data(obj, data_type_name)


def _data_value(data: Any, *names: str) -> Any:
    """
    Reads the first available attribute from a Cassiopeia data object.

    Parameters:
    ----------
    data : Any
        Cassiopeia internal data object.
    *names : str
        Candidate attribute names to read.

    Returns:
    -------
    Any
        First non-None attribute value, or None when absent.
    """
    if data is None:
        return None
    for name in names:
        if isinstance(data, dict) and data.get(name) is not None:
            return data.get(name)
        data_dict = getattr(data, "__dict__", {})
        if isinstance(data_dict, dict) and data_dict.get(name) is not None:
            return data_dict.get(name)
        try:
            value = getattr(data, name)
        except (AttributeError, KeyError, TypeError, ValueError):
            continue
        if value is not None:
            return value
    return None


def _raw_data_value(data: Any, *names: str) -> Any:
    """
    Reads stored data attributes without invoking Cassiopeia computed properties.

    Parameters:
    ----------
    data : Any
        Cassiopeia internal data object or dictionary.
    *names : str
        Candidate stored field names.

    Returns:
    -------
    Any
        First non-None stored value, or None when absent.
    """
    if data is None:
        return None
    for name in names:
        if isinstance(data, dict) and data.get(name) is not None:
            return data.get(name)
        data_dict = getattr(data, "__dict__", {})
        if isinstance(data_dict, dict) and data_dict.get(name) is not None:
            return data_dict.get(name)
    return None


def _optional_attr(obj: Any, *names: str, default: Any = None) -> Any:
    """
    Reads the first available public attribute without treating absence as an error.

    Parameters:
    ----------
    obj : Any
        Object or dictionary to read from.
    *names : str
        Candidate attribute names to read.
    default : Any
        Value returned when no candidate is available.

    Returns:
    -------
    Any
        First non-None attribute value, or the supplied default.
    """
    if obj is None:
        return default
    for name in names:
        if isinstance(obj, dict) and obj.get(name) is not None:
            return obj.get(name)
        try:
            value = getattr(obj, name)
        except (AttributeError, KeyError, TypeError, ValueError):
            continue
        if value is not None:
            return value
    return default


def _required_attr(obj: Any, name: str, description: str) -> Any:
    """
    Reads a required attribute from a provider object.

    Parameters:
    ----------
    obj : Any
        Object or dictionary to read from.
    name : str
        Attribute name to read.
    description : str
        Human-readable field description for error messages.

    Returns:
    -------
    Any
        Attribute value when present.
    """
    value = _optional_attr(obj, name)
    if value is None:
        raise RiotAPIError(502, f"Cassiopeia response did not include {description}.")
    return value


def _first(*values: Any) -> Any:
    """
    Returns the first value that is not None.

    Parameters:
    ----------
    *values : Any
        Candidate values.

    Returns:
    -------
    Any
        First non-None value, or None when all candidates are None.
    """
    for value in values:
        if value is not None:
            return value
    return None


def _participant_perks(participant_data: Any) -> dict[str, Any] | None:
    """
    Builds a JSON-safe participant perks snapshot from Cassiopeia data.

    Parameters:
    ----------
    participant_data : Any
        Cassiopeia ParticipantData object.

    Returns:
    -------
    dict[str, Any] | None
        Perks snapshot when available.
    """
    perks = _data_value(participant_data, "perks")
    stat_perks = _data_value(participant_data, "stat_perks", "statPerks")
    if perks is None and stat_perks is None:
        return None
    return json_safe({"perks": perks or {}, "statPerks": stat_perks or {}})


def _objectives_to_payload(objectives: Any) -> dict[str, TeamObjectiveSnapshot]:
    """
    Converts Cassiopeia team objectives into Match-V5 objective JSON.

    Parameters:
    ----------
    objectives : Any
        Objective dictionary from Cassiopeia team data.

    Returns:
    -------
    dict[str, TeamObjectiveSnapshot]
        Objective summary keyed by objective name.
    """
    if not objectives:
        return {}
    objective_payload: dict[str, TeamObjectiveSnapshot] = {}
    for key, objective in dict(objectives).items():
        objective_payload[str(key)] = TeamObjectiveSnapshot(
            first=_data_value(objective, "first"),
            kills=_data_value(objective, "kills"),
        )
    return objective_payload


def _bans_to_payload(bans: Any) -> list[dict[str, Any]]:
    """
    Converts Cassiopeia team bans into Match-V5 ban JSON.

    Parameters:
    ----------
    bans : Any
        Ban collection from Cassiopeia team data.

    Returns:
    -------
    list[dict[str, Any]]
        Ban entries with champion IDs and pick turns when available.
    """
    if not bans:
        return []
    payload = []
    for index, ban in enumerate(list(bans), start=1):
        payload.append(
            {
                "championId": _first(_data_value(ban, "championId"), _object_id(ban)),
                "pickTurn": _first(_data_value(ban, "pickTurn"), index),
            }
        )
    return payload


def _position_to_payload(position: Any) -> dict[str, Any] | None:
    """
    Converts a Cassiopeia position object into a JSON coordinate dictionary.

    Parameters:
    ----------
    position : Any
        Cassiopeia Position object, internal data object, or dictionary.

    Returns:
    -------
    dict[str, Any] | None
        Position dictionary with x and y coordinates when available.
    """
    if position is None:
        return None
    if isinstance(position, dict):
        return position
    position_data = _core_data(position, "PositionData")
    x = _first(_data_value(position_data, "x"), _optional_attr(position, "x"))
    y = _first(_data_value(position_data, "y"), _optional_attr(position, "y"))
    if x is None and y is None:
        return None
    return {"x": x, "y": y}


def _platform_code(value: Any) -> str:
    """
    Converts a Cassiopeia platform value into a Riot platform code.

    Parameters:
    ----------
    value : Any
        Platform enum, string, or compatible object.

    Returns:
    -------
    str
        Riot platform code such as "BR1" or "NA1".
    """
    raw_value = _enum_value(value)
    return str(raw_value).upper()


def _side_to_team_id(value: Any) -> int | None:
    """
    Converts a Cassiopeia side value into Riot team ID.

    Parameters:
    ----------
    value : Any
        Side enum, string, or integer.

    Returns:
    -------
    int | None
        Riot team ID 100 or 200 when known.
    """
    raw_value = _enum_value(value)
    safe_value = _safe_int(raw_value)
    if safe_value is not None:
        return safe_value
    if raw_value is None:
        return None
    normalized = str(raw_value).lower()
    if "blue" in normalized:
        return 100
    if "red" in normalized:
        return 200
    return None


def _queue_id(value: Any) -> int | None:
    """
    Converts a Cassiopeia queue value into a Riot queue ID.

    Parameters:
    ----------
    value : Any
        Queue enum, integer, or compatible object.

    Returns:
    -------
    int | None
        Riot queue ID when available.
    """
    return _safe_int(_first(_object_id(value), _enum_value(value), value))


def _match_lane_value(value: Any) -> str | None:
    """
    Converts a Cassiopeia lane value into a Riot match-position string.

    Parameters:
    ----------
    value : Any
        Lane enum, string, or compatible object.

    Returns:
    -------
    str | None
        Riot lane or position value when available.
    """
    raw_value = _enum_value(value)
    if raw_value is None:
        return None
    return str(raw_value)


def _string_value(value: Any) -> str | None:
    """
    Converts a Cassiopeia enum-like value into a string.

    Parameters:
    ----------
    value : Any
        Enum-like value, string, or None.

    Returns:
    -------
    str | None
        String representation when available.
    """
    raw_value = _enum_value(value)
    if raw_value is None:
        return None
    return str(raw_value)


def _split_riot_id(value: str | None) -> tuple[str | None, str | None]:
    """
    Splits a Riot ID string into game name and tag line when available.

    Parameters:
    ----------
    value : str | None
        Riot ID in the form "gameName#tagLine".

    Returns:
    -------
    tuple[str | None, str | None]
        Game name and tag line components, or None values when absent.
    """
    if not value or "#" not in value:
        return value, None
    game_name, tag_line = value.rsplit("#", 1)
    return game_name or None, tag_line or None


def _enum_value(value: Any) -> Any:
    """
    Reads the primitive value from enum-like objects.

    Parameters:
    ----------
    value : Any
        Enum-like object, primitive value, or None.

    Returns:
    -------
    Any
        Primitive enum value when available.
    """
    if value is None:
        return None
    candidate = getattr(value, "value", None)
    if candidate is not None:
        return candidate
    return value


def _object_id(value: Any) -> Any:
    """
    Reads an ID from an object, enum, dictionary, or primitive.

    Parameters:
    ----------
    value : Any
        Object or primitive value.

    Returns:
    -------
    Any
        ID value when available.
    """
    if value is None:
        return None
    if isinstance(value, dict):
        return _first(value.get("id"), value.get("key"))
    direct = _optional_attr(value, "id")
    if direct is not None:
        return direct
    return None


def _object_name(value: Any) -> str | None:
    """
    Reads a display name from an object or dictionary.

    Parameters:
    ----------
    value : Any
        Object or dictionary.

    Returns:
    -------
    str | None
        Name when available.
    """
    if value is None:
        return None
    if isinstance(value, dict):
        return _first(value.get("name"), value.get("key"))
    return _optional_attr(value, "name")


def _to_millis(value: Any) -> int | None:
    """
    Converts time-like values into epoch or duration milliseconds.

    Parameters:
    ----------
    value : Any
        Arrow, datetime, timedelta, integer, or float value.

    Returns:
    -------
    int | None
        Millisecond value when conversion succeeds.
    """
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return int(value)
    if isinstance(value, datetime):
        return int(value.timestamp() * 1000)
    if isinstance(value, timedelta):
        return int(value.total_seconds() * 1000)
    int_timestamp = getattr(value, "int_timestamp", None)
    if int_timestamp is not None:
        return int(int_timestamp * 1000)
    timestamp = getattr(value, "timestamp", None)
    if callable(timestamp):
        return int(timestamp() * 1000)
    return _safe_int(value)


def _to_seconds(value: Any) -> int | None:
    """
    Converts time-like values into seconds.

    Parameters:
    ----------
    value : Any
        Timedelta, integer, float, or compatible object.

    Returns:
    -------
    int | None
        Second value when conversion succeeds.
    """
    if value is None:
        return None
    if isinstance(value, timedelta):
        return int(value.total_seconds())
    if isinstance(value, (int, float)):
        return int(value)
    return _safe_int(value)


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


def _json_safe(value: Any) -> Any:
    """
    Converts nested values into SQLite/PostgreSQL JSON-compatible primitives.

    Parameters:
    ----------
    value : Any
        Value to serialize into a JSON-compatible shape.

    Returns:
    -------
    Any
        JSON-compatible value composed of dicts, lists, strings, numbers, booleans, and None.
    """
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, timedelta):
        return int(value.total_seconds() * 1000)
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(item) for item in value]
    raw_value = getattr(value, "value", None)
    if raw_value is not None:
        return _json_safe(raw_value)
    return str(value)
