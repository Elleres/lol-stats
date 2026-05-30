"""Lifecycle bridge between the FastAPI process and the local Discord bot."""

from __future__ import annotations

import importlib.util
import logging
from pathlib import Path
from types import ModuleType
from typing import Any

from app.settings import BASE_DIR, get_discord_bot_autostart_enabled, get_discord_bot_token

LOGGER = logging.getLogger(__name__)
BOT_PATH = BASE_DIR / "discord-bot" / "bot.py"
_BOT_MODULE: ModuleType | None = None


def start_discord_bot() -> bool:
    """
    Starts the local Discord bot in the current API process.

    Parameters:
    ----------
    None

    Returns:
    -------
    bool
        True when the bot startup was requested successfully.
    """
    if not get_discord_bot_autostart_enabled():
        return False
    if not get_discord_bot_token():
        LOGGER.info("Discord bot autostart skipped because DISCORD_BOT_TOKEN is not configured.")
        return False
    try:
        module = _load_bot_module()
        return bool(module.start_background())
    except Exception as exc:
        LOGGER.exception("Discord bot startup failed: %s", exc)
        return False


def stop_discord_bot() -> None:
    """
    Stops the local Discord bot when it is running.

    Parameters:
    ----------
    None

    Returns:
    -------
    None
        The function requests bot shutdown as a side effect.
    """
    if _BOT_MODULE is None:
        return
    try:
        _BOT_MODULE.stop_background()
    except Exception as exc:
        LOGGER.exception("Discord bot shutdown failed: %s", exc)


def notify_live_game_via_discord_bot(payload: dict[str, Any], timeout_seconds: int = 10) -> None:
    """
    Sends one live-game notification through the local Discord bot.

    Parameters:
    ----------
    payload : dict[str, Any]
        Generic live-game payload produced by the monitor.
    timeout_seconds : int
        Maximum number of seconds to wait for the bot send operation.

    Returns:
    -------
    None
        The bot posts the notification to Discord as a side effect.
    """
    module = _load_bot_module()
    module.notify_live_game(payload, timeout_seconds=timeout_seconds)


def notify_loss_mock_via_discord_bot(payload: dict[str, Any], timeout_seconds: int = 10) -> None:
    """
    Sends one loss-mock notification through the local Discord bot.

    Parameters:
    ----------
    payload : dict[str, Any]
        Generic loss-mock payload produced by the monitor.
    timeout_seconds : int
        Maximum number of seconds to wait for the bot send operation.

    Returns:
    -------
    None
        The bot posts the notification to Discord as a side effect.
    """
    module = _load_bot_module()
    module.notify_loss_mock(payload, timeout_seconds=timeout_seconds)


def _load_bot_module() -> ModuleType:
    """
    Loads the local Discord bot module from backend/discord-bot/bot.py.

    Parameters:
    ----------
    None

    Returns:
    -------
    ModuleType
        Loaded Python module exposing bot lifecycle functions.
    """
    global _BOT_MODULE
    if _BOT_MODULE is not None:
        return _BOT_MODULE
    if not BOT_PATH.exists():
        raise FileNotFoundError(f"Discord bot file not found: {BOT_PATH}")
    spec = importlib.util.spec_from_file_location("lol_stats_discord_bot", BOT_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Could not load Discord bot module from {BOT_PATH}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    _BOT_MODULE = module
    return module
