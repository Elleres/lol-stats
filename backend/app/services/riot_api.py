"""Raw HTTP client for Riot API consumption."""

import time
from typing import Any
from urllib.parse import quote

import requests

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


class RiotAPIError(RuntimeError):
    """Exception raised when Riot API returns an unsuccessful response."""

    def __init__(self, status_code: int, message: str, payload: dict[str, Any] | None = None) -> None:
        """
        Stores Riot API response metadata in an exception object.

        Parameters:
        ----------
        status_code : int
            The HTTP status code returned by Riot API.
        message : str
            A human-readable error message.
        payload : dict[str, Any] | None
            The parsed Riot API error body when available.

        Returns:
        -------
        None
            The constructor initializes the exception instance.
        """
        super().__init__(message)
        self.status_code = status_code
        self.payload = payload or {}


class RiotAPIClient:
    """Low-level Riot API client with retries and rate-limit handling."""

    def __init__(self, api_key: str | None = None, timeout_seconds: int = 20, max_retries: int = 2) -> None:
        """
        Initializes the Riot API HTTP client.

        Parameters:
        ----------
        api_key : str | None
            Riot API key. If omitted, RIOT_API_KEY is read from the environment.
        timeout_seconds : int
            Timeout in seconds for each outbound HTTP request.
        max_retries : int
            Maximum number of retries for rate-limited or transient responses.

        Returns:
        -------
        None
            The constructor prepares client configuration for future requests.
        """
        self.api_key = (api_key or get_riot_api_key() or "").strip()
        if not self.api_key:
            raise ValueError("RIOT_API_KEY is required to call Riot API.")
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries

    def get_account_by_riot_id(self, game_name: str, tag_line: str, regional_route: str) -> dict[str, Any]:
        """
        Fetches account data by Riot ID using Account-V1.

        Parameters:
        ----------
        game_name : str
            The Riot ID game name, such as "Faker".
        tag_line : str
            The Riot ID tag line, such as "KR1".
        regional_route : str
            Riot regional route, such as "americas", "europe", "asia", or "sea".

        Returns:
        -------
        dict[str, Any]
            Account payload containing at least the player's PUUID.
        """
        encoded_game_name = quote(game_name, safe="")
        encoded_tag_line = quote(tag_line, safe="")
        path = f"/riot/account/v1/accounts/by-riot-id/{encoded_game_name}/{encoded_tag_line}"
        return self._get(regional_route, path)

    def get_summoner_by_puuid(self, puuid: str, platform_route: str) -> dict[str, Any]:
        """
        Fetches League summoner metadata by PUUID using Summoner-V4.

        Parameters:
        ----------
        puuid : str
            Globally unique Riot player identifier.
        platform_route : str
            Riot platform route, such as "br1", "na1", "euw1", or "kr".

        Returns:
        -------
        dict[str, Any]
            Summoner payload containing encrypted IDs, profile icon, and level.
        """
        encoded_puuid = quote(puuid, safe="")
        path = f"/lol/summoner/v4/summoners/by-puuid/{encoded_puuid}"
        return self._get(platform_route, path)

    def get_match_ids_by_puuid(
        self,
        puuid: str,
        regional_route: str,
        start: int = 0,
        count: int = 20,
    ) -> list[str]:
        """
        Fetches recent League match IDs for a PUUID using Match-V5.

        Parameters:
        ----------
        puuid : str
            Globally unique Riot player identifier.
        regional_route : str
            Riot regional route, such as "americas", "europe", "asia", or "sea".
        start : int
            Zero-based pagination offset.
        count : int
            Maximum number of match IDs to return.

        Returns:
        -------
        list[str]
            Ordered list of Riot match IDs.
        """
        encoded_puuid = quote(puuid, safe="")
        path = f"/lol/match/v5/matches/by-puuid/{encoded_puuid}/ids"
        response = self._get(regional_route, path, params={"start": start, "count": count})
        return list(response)

    def get_match(self, match_id: str, regional_route: str) -> dict[str, Any]:
        """
        Fetches a full League match payload by match ID using Match-V5.

        Parameters:
        ----------
        match_id : str
            Riot match identifier, such as "BR1_1234567890".
        regional_route : str
            Riot regional route, such as "americas", "europe", "asia", or "sea".

        Returns:
        -------
        dict[str, Any]
            Full Match-V5 payload with metadata and info sections.
        """
        encoded_match_id = quote(match_id, safe="")
        path = f"/lol/match/v5/matches/{encoded_match_id}"
        return self._get(regional_route, path)

    def get_match_timeline(self, match_id: str, regional_route: str) -> dict[str, Any]:
        """
        Fetches a League match timeline payload by match ID using Match-V5.

        Parameters:
        ----------
        match_id : str
            Riot match identifier, such as "BR1_1234567890".
        regional_route : str
            Riot regional route, such as "americas", "europe", "asia", or "sea".

        Returns:
        -------
        dict[str, Any]
            Full Match-V5 timeline payload containing frames and events.
        """
        encoded_match_id = quote(match_id, safe="")
        path = f"/lol/match/v5/matches/{encoded_match_id}/timeline"
        return self._get(regional_route, path)

    def _get(self, route: str, path: str, params: dict[str, Any] | None = None) -> Any:
        """
        Executes a Riot API GET request with basic retry and 429 handling.

        Parameters:
        ----------
        route : str
            Riot host route prefix, such as "br1" or "americas".
        path : str
            API path beginning with a slash.
        params : dict[str, Any] | None
            Optional query-string parameters.

        Returns:
        -------
        Any
            Parsed JSON response returned by Riot API.
        """
        url = f"https://{route.lower()}.api.riotgames.com{path}"
        headers = {"X-Riot-Token": self.api_key}
        attempts = self.max_retries + 1

        for attempt in range(attempts):
            response = requests.get(url, headers=headers, params=params, timeout=self.timeout_seconds)
            if response.status_code == 429 and attempt < attempts - 1:
                retry_after = int(response.headers.get("Retry-After", "1"))
                time.sleep(max(retry_after, 1))
                continue
            if response.status_code in {500, 502, 503, 504} and attempt < attempts - 1:
                time.sleep(2**attempt)
                continue
            if response.ok:
                return response.json()
            raise self._build_error(response)

        raise RiotAPIError(500, "Riot API request failed after all retry attempts.")

    def _build_error(self, response: requests.Response) -> RiotAPIError:
        """
        Converts an unsuccessful HTTP response into a RiotAPIError.

        Parameters:
        ----------
        response : requests.Response
            The unsuccessful response returned by Riot API.

        Returns:
        -------
        RiotAPIError
            Exception containing status code and parsed error details.
        """
        try:
            payload = response.json()
        except ValueError:
            payload = {"status": {"message": response.text, "status_code": response.status_code}}

        message = payload.get("status", {}).get("message", "Riot API request failed.")
        return RiotAPIError(response.status_code, message, payload)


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
        Riot regional route required by Account-V1 and Match-V5.
    """
    normalized = platform_route.lower()
    if normalized not in PLATFORM_TO_REGIONAL_ROUTE:
        raise ValueError(f"Unsupported Riot platform route: {platform_route}")
    return PLATFORM_TO_REGIONAL_ROUTE[normalized]
