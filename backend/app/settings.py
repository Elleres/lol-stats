"""Application settings loaded from environment variables and local .env."""

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = BASE_DIR / "data"

load_dotenv(BASE_DIR / ".env", override=True)


def get_database_url() -> str:
    """
    Returns the configured database URL.

    Parameters:
    ----------
    None

    Returns:
    -------
    str
        Database connection URL, defaulting to the local SQLite database.
    """
    default_database_url = f"sqlite:///{DATA_DIR / 'riot_stats.db'}"
    return os.getenv("DATABASE_URL", default_database_url).strip()


def get_riot_api_key() -> str | None:
    """
    Returns the configured Riot API key without surrounding whitespace.

    Parameters:
    ----------
    None

    Returns:
    -------
    str | None
        Riot API key from RIOT_API_KEY, or None when it is not configured.
    """
    api_key = os.getenv("RIOT_API_KEY")
    if api_key is None:
        return None
    return api_key.strip()


def get_live_game_monitor_enabled() -> bool:
    """
    Returns whether the live-game monitor should start with the backend.

    Parameters:
    ----------
    None

    Returns:
    -------
    bool
        True when LIVE_GAME_MONITOR_ENABLED is enabled or omitted.
    """
    return _get_bool("LIVE_GAME_MONITOR_ENABLED", True)


def get_live_game_monitor_interval_seconds() -> int:
    """
    Returns the live-game monitor polling interval.

    Parameters:
    ----------
    None

    Returns:
    -------
    int
        Polling interval in seconds, with a minimum of 30 seconds.
    """
    raw_value = os.getenv("LIVE_GAME_MONITOR_INTERVAL_SECONDS", "30").strip()
    try:
        interval_seconds = int(raw_value)
    except ValueError:
        interval_seconds = 30
    return max(interval_seconds, 30)


def get_discord_bot_notification_timeout_seconds() -> int:
    """
    Returns the timeout used when sending Discord bot notifications.

    Parameters:
    ----------
    None

    Returns:
    -------
    int
        Discord bot notification timeout in seconds.
    """
    raw_value = os.getenv("DISCORD_BOT_NOTIFICATION_TIMEOUT_SECONDS", "10").strip()
    try:
        timeout_seconds = int(raw_value)
    except ValueError:
        timeout_seconds = 10
    return max(timeout_seconds, 1)


def get_live_game_notify_queue_ids() -> set[int]:
    """
    Returns queue IDs that should trigger live-game notifications.

    Parameters:
    ----------
    None

    Returns:
    -------
    set[int]
        Queue IDs configured in LIVE_GAME_NOTIFY_QUEUE_IDS. Defaults to ranked Solo/Duo and Flex.
    """
    return _split_int_set(os.getenv("LIVE_GAME_NOTIFY_QUEUE_IDS"), {420, 440})


def get_discord_bot_token() -> str | None:
    """
    Returns the configured Discord bot token.

    Parameters:
    ----------
    None

    Returns:
    -------
    str | None
        Discord bot token from DISCORD_BOT_TOKEN, or None when not configured.
    """
    token = os.getenv("DISCORD_BOT_TOKEN")
    if token is None:
        return None
    return token.strip() or None


def get_discord_bot_autostart_enabled() -> bool:
    """
    Returns whether the Discord bot should start with the API process.

    Parameters:
    ----------
    None

    Returns:
    -------
    bool
        True when DISCORD_BOT_AUTOSTART_ENABLED is enabled or omitted.
    """
    return _get_bool("DISCORD_BOT_AUTOSTART_ENABLED", True)


def get_discord_bot_notifications_enabled() -> bool:
    """
    Returns whether live-game notifications should be sent to the embedded bot.

    Parameters:
    ----------
    None

    Returns:
    -------
    bool
        True when DISCORD_BOT_NOTIFICATIONS_ENABLED is enabled or omitted.
    """
    return _get_bool("DISCORD_BOT_NOTIFICATIONS_ENABLED", True)


def get_discord_notification_channel_id() -> int | None:
    """
    Returns the Discord channel ID used for live-game notifications.

    Parameters:
    ----------
    None

    Returns:
    -------
    int | None
        Discord channel ID from DISCORD_NOTIFICATION_CHANNEL_ID, or None when absent.
    """
    raw_value = os.getenv("DISCORD_NOTIFICATION_CHANNEL_ID")
    if raw_value is None or raw_value.strip() == "":
        return None
    try:
        return int(raw_value.strip())
    except ValueError:
        return None


def _get_bool(name: str, default: bool) -> bool:
    """
    Reads a boolean setting from the process environment.

    Parameters:
    ----------
    name : str
        Environment variable name.
    default : bool
        Value returned when the variable is absent or empty.

    Returns:
    -------
    bool
        Parsed boolean setting.
    """
    raw_value = os.getenv(name)
    if raw_value is None or raw_value.strip() == "":
        return default
    return raw_value.strip().lower() in {"1", "true", "yes", "on"}


def _split_int_set(raw_value: str | None, default: set[int]) -> set[int]:
    """
    Splits an integer-list setting into a set of integers.

    Parameters:
    ----------
    raw_value : str | None
        Raw setting value separated by commas, semicolons, or newlines.
    default : set[int]
        Value returned when the setting is absent or has no valid integers.

    Returns:
    -------
    set[int]
        Parsed integer set.
    """
    if not raw_value:
        return set(default)
    values = set()
    for item in raw_value.replace(";", ",").replace("\n", ",").split(","):
        try:
            values.add(int(item.strip()))
        except ValueError:
            continue
    return values or set(default)
