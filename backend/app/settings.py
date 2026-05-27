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

