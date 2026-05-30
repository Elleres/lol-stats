import asyncio
import json
import os
import threading
from pathlib import Path
from typing import Any

import discord
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv


load_dotenv(Path(__file__).resolve().parents[1] / ".env", override=True)


def int_env(name: str, default: int) -> int:
    """
    Reads an integer environment variable with a safe fallback.

    Parameters:
    ----------
    name : str
        Environment variable name.
    default : int
        Value returned when the variable is absent, empty, or invalid.

    Returns:
    -------
    int
        Parsed integer value or the fallback.
    """
    raw_value = os.getenv(name)
    if raw_value is None or raw_value.strip() == "":
        return default
    try:
        return int(raw_value.strip())
    except ValueError:
        return default


DISCORD_BOT_TOKEN = os.getenv("DISCORD_BOT_TOKEN")
DISCORD_SERVER_ID = int_env("DISCORD_SERVER_ID", 1275575577818038322)
DISCORD_NOTIFICATION_CHANNEL_ID = int_env("DISCORD_NOTIFICATION_CHANNEL_ID", 0)
BOT_CONFIG_FILE = Path(os.getenv("DISCORD_BOT_CONFIG_FILE", Path(__file__).with_name("config.json")))

QUEUE_NAMES = {
    0: "Custom Game",
    400: "Normal Draft",
    420: "Ranked Solo/Duo",
    430: "Normal Blind",
    440: "Ranked Flex",
    450: "ARAM",
    480: "Swiftplay",
    490: "Quickplay",
    700: "Clash",
    720: "ARAM Clash",
    830: "Co-op vs. AI Intro",
    840: "Co-op vs. AI Beginner",
    850: "Co-op vs. AI Intermediate",
    900: "URF",
    1020: "One for All",
    1300: "Nexus Blitz",
    1400: "Ultimate Spellbook",
    1700: "Arena",
    1710: "Arena",
    1750: "Arena",
    1900: "URF",
    2000: "Tutorial",
    2010: "Tutorial",
    2020: "Tutorial",
}

MAP_NAMES = {
    1: "Summoner's Rift",
    2: "Summoner's Rift",
    3: "The Proving Grounds",
    8: "The Crystal Scar",
    10: "Twisted Treeline",
    11: "Summoner's Rift",
    12: "Howling Abyss",
    14: "Butcher's Bridge",
    16: "Cosmic Ruins",
    18: "Valoran City Park",
    19: "Substructure 43",
    20: "Crash Site",
    21: "Nexus Blitz",
    22: "Convergence",
    30: "Rings of Wrath",
    33: "Final City",
}

ROLE_ORDER = {
    "TOP": 0,
    "JUNGLE": 1,
    "JNG": 1,
    "MID": 2,
    "MIDDLE": 2,
    "CENTER": 2,
    "BOTTOM": 3,
    "BOT": 3,
    "ADC": 3,
    "CARRY": 3,
    "DUO_CARRY": 3,
    "SUPPORT": 4,
    "SUP": 4,
    "UTILITY": 4,
    "DUO_SUPPORT": 4,
}

ROLE_LABELS = {
    0: "TOP",
    1: "JNG",
    2: "MID",
    3: "ADC",
    4: "SUP",
}

guild = discord.Object(id=DISCORD_SERVER_ID)
bot = commands.Bot(command_prefix="/", intents=discord.Intents.default())
_ready_event = threading.Event()
_bot_thread: threading.Thread | None = None


def load_bot_config() -> dict[str, Any]:
    """
    Loads the Discord bot local configuration from disk.

    Parameters:
    ----------
    None

    Returns:
    -------
    dict[str, Any]
        Bot configuration payload.
    """
    if not BOT_CONFIG_FILE.exists():
        return {}
    with BOT_CONFIG_FILE.open("r", encoding="utf-8") as file:
        return json.load(file)


def save_bot_config(data: dict[str, Any]) -> None:
    """
    Saves the Discord bot local configuration to disk.

    Parameters:
    ----------
    data : dict[str, Any]
        Bot configuration payload to persist.

    Returns:
    -------
    None
        The function writes the config file as a side effect.
    """
    BOT_CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    with BOT_CONFIG_FILE.open("w", encoding="utf-8") as file:
        json.dump(data, file, indent=2, ensure_ascii=False)
        file.write("\n")


def get_notification_channel_id() -> int:
    """
    Returns the Discord channel ID used for live-game notifications.

    Parameters:
    ----------
    None

    Returns:
    -------
    int
        Channel ID saved by the bot command, or the environment fallback.
    """
    config_value = load_bot_config().get("notification_channel_id")
    try:
        if config_value:
            return int(config_value)
    except (TypeError, ValueError):
        pass
    return DISCORD_NOTIFICATION_CHANNEL_ID


def normalize_discord_user_ids(values: list[Any]) -> list[str]:
    """
    Normalizes Discord user identifiers for storage and mention rendering.

    Parameters:
    ----------
    values : list[Any]
        Raw Discord IDs, mentions, or user-like values.

    Returns:
    -------
    list[str]
        Deduplicated numeric Discord user IDs preserving first-seen order.
    """
    normalized_ids = []
    seen_ids = set()
    for value in values:
        digits = "".join(character for character in str(value or "") if character.isdigit())
        if not digits or digits in seen_ids:
            continue
        normalized_ids.append(digits)
        seen_ids.add(digits)
    return normalized_ids


def sync_backend_player(
    game_name: str,
    tag_line: str,
    platform_route: str,
    mock_on_loss: bool,
):
    """
    Creates or refreshes one tracked player directly in the backend database.

    Parameters:
    ----------
    game_name : str
        Riot ID game name.
    tag_line : str
        Riot ID tag line.
    platform_route : str
        Riot platform route.
    mock_on_loss : bool
        Whether loss-mock notifications should be enabled.

    Returns:
    -------
    Any
        Backend Jogador row returned by the player service.
    """
    from app.database import SessionLocal
    from app.services.jogador_service import sincronizar_jogador

    with SessionLocal() as db:
        return sincronizar_jogador(
            db,
            game_name,
            tag_line,
            platform_route,
            mock_on_loss=mock_on_loss,
        )


def update_backend_loss_mock(game_name: str, tag_line: str, platform_route: str, enabled: bool) -> bool:
    """
    Updates the backend tracked-player loss-mock flag when the player exists.

    Parameters:
    ----------
    game_name : str
        Riot ID game name.
    tag_line : str
        Riot ID tag line.
    platform_route : str
        Riot platform route.
    enabled : bool
        Whether loss-mock notifications should be enabled.

    Returns:
    -------
    bool
        True when a backend player row was found and updated.
    """
    from app.database import SessionLocal
    from app.services.jogador_service import obter_jogador_por_riot_id

    with SessionLocal() as db:
        jogador = obter_jogador_por_riot_id(db, game_name, tag_line, platform_route)
        if jogador is None:
            return False
        jogador.mock_on_loss = enabled
        db.commit()
        return True


def update_backend_discord_user_link(
    game_name: str,
    tag_line: str,
    platform_route: str,
    user_id: int,
    linked: bool,
    enable_loss_mock: bool = False,
) -> bool:
    """
    Adds or removes one Discord user association in the backend database.

    Parameters:
    ----------
    game_name : str
        Riot ID game name.
    tag_line : str
        Riot ID tag line.
    platform_route : str
        Riot platform route.
    user_id : int
        Discord user ID to link or unlink.
    linked : bool
        True to add the user, False to remove the user.
    enable_loss_mock : bool
        Whether to enable loss notifications while linking.

    Returns:
    -------
    bool
        True when a backend player row was found and updated.
    """
    from app.database import SessionLocal
    from app.services.jogador_service import atualizar_jogador_configuracao, obter_jogador_por_riot_id

    with SessionLocal() as db:
        jogador = obter_jogador_por_riot_id(db, game_name, tag_line, platform_route)
        if jogador is None:
            return False
        target_user_id = str(user_id)
        user_ids = normalize_discord_user_ids(jogador.discord_user_ids or [])
        if linked and target_user_id not in user_ids:
            user_ids.append(target_user_id)
        elif not linked:
            user_ids = [existing_user_id for existing_user_id in user_ids if existing_user_id != target_user_id]
        atualizar_jogador_configuracao(
            db,
            jogador.id,
            mock_on_loss=True if linked and enable_loss_mock else None,
            discord_user_ids=user_ids,
        )
        return True


def delete_backend_player(game_name: str, tag_line: str, platform_route: str) -> bool:
    """
    Deletes a backend tracked player and all of its locally stored data.

    Parameters:
    ----------
    game_name : str
        Riot ID game name.
    tag_line : str
        Riot ID tag line.
    platform_route : str
        Riot platform route.

    Returns:
    -------
    bool
        True when a backend player row was found and deleted.
    """
    from app.database import SessionLocal
    from app.services.jogador_service import deletar_jogador, obter_jogador_por_riot_id

    with SessionLocal() as db:
        jogador = obter_jogador_por_riot_id(db, game_name, tag_line, platform_route)
        if jogador is None:
            return False
        return deletar_jogador(db, jogador.id)


def reset_backend_live_notification(game_name: str, tag_line: str, platform_route: str, game_id: str | None = None):
    """
    Resets stored live-game notification delivery for one backend player.

    Parameters:
    ----------
    game_name : str
        Riot ID game name.
    tag_line : str
        Riot ID tag line.
    platform_route : str
        Riot platform route.
    game_id : str | None
        Optional Riot game ID. When omitted, the latest notification is reset.

    Returns:
    -------
    Any
        Reset result returned by the backend monitor service.
    """
    from app.database import SessionLocal
    from app.services.jogador_service import obter_jogador_por_riot_id
    from app.services.monitoramento_service import resetar_entrega_notificacao_jogador

    with SessionLocal() as db:
        jogador = obter_jogador_por_riot_id(db, game_name, tag_line, platform_route)
        if jogador is None:
            raise ValueError("Player was not found in the backend database.")
        return resetar_entrega_notificacao_jogador(db, jogador.id, game_id)


def start_background():
    """
    Starts the Discord bot in a background thread.

    Parameters:
    ----------
    None

    Returns:
    -------
    bool
        True when the bot thread is running or was started.
    """
    global _bot_thread
    if _bot_thread is not None and _bot_thread.is_alive():
        return True
    if not DISCORD_BOT_TOKEN:
        raise RuntimeError("DISCORD_BOT_TOKEN is required to start the Discord bot.")
    _ready_event.clear()
    _bot_thread = threading.Thread(target=_run_bot, name="discord-bot", daemon=True)
    _bot_thread.start()
    return True


def stop_background():
    """
    Stops the Discord bot background thread.

    Parameters:
    ----------
    None

    Returns:
    -------
    None
        The function schedules bot shutdown as a side effect.
    """
    if _bot_thread is None or not _bot_thread.is_alive() or bot.is_closed():
        return
    future = asyncio.run_coroutine_threadsafe(bot.close(), bot.loop)
    future.result(timeout=10)


def notify_live_game(payload: dict[str, Any], timeout_seconds: int = 10):
    """
    Sends one live-game notification through the running Discord bot.

    Parameters:
    ----------
    payload : dict[str, Any]
        Generic live-game payload produced by the API monitor.
    timeout_seconds : int
        Maximum number of seconds to wait for the bot to become ready and send.

    Returns:
    -------
    None
        The bot sends a Discord message as a side effect.
    """
    if not get_notification_channel_id():
        raise RuntimeError("Notification channel is not configured. Run /set_notification_channel in Discord.")
    if not start_background():
        raise RuntimeError("Discord bot could not be started.")
    if not _ready_event.wait(timeout=timeout_seconds):
        raise RuntimeError("Discord bot was not ready before notification timeout.")
    future = asyncio.run_coroutine_threadsafe(_send_live_game_notification(payload), bot.loop)
    future.result(timeout=timeout_seconds)


def notify_loss_mock(payload: dict[str, Any], timeout_seconds: int = 10):
    """
    Sends a loss-mock notification through the background Discord bot.

    Parameters:
    ----------
    payload : dict[str, Any]
        Generic loss-mock payload produced by the API monitor.
    timeout_seconds : int
        Maximum number of seconds to wait for the bot to become ready and send.

    Returns:
    -------
    None
        The bot sends a Discord message as a side effect.
    """
    if not get_notification_channel_id():
        raise RuntimeError("Notification channel is not configured. Run /set_notification_channel in Discord.")
    if not start_background():
        raise RuntimeError("Discord bot could not be started.")
    if not _ready_event.wait(timeout=timeout_seconds):
        raise RuntimeError("Discord bot was not ready before notification timeout.")
    future = asyncio.run_coroutine_threadsafe(_send_loss_mock_notification(payload), bot.loop)
    future.result(timeout=timeout_seconds)


async def _send_live_game_notification(payload: dict[str, Any]):
    """
    Sends one live-game Discord message.

    Parameters:
    ----------
    payload : dict[str, Any]
        Generic live-game payload produced by the API monitor.

    Returns:
    -------
    None
        The coroutine sends a Discord message as a side effect.
    """
    channel_id = get_notification_channel_id()
    channel = bot.get_channel(channel_id)
    if channel is None:
        try:
            channel = await bot.fetch_channel(channel_id)
        except discord.NotFound as exc:
            raise RuntimeError(
                f"Discord notification channel {channel_id} was not found or is not visible to the bot. "
                "Run /set_notification_channel in the target channel and check bot permissions."
            ) from exc
    await channel.send(content=_live_game_content(payload), embed=_live_game_embed(payload))


async def _send_loss_mock_notification(payload: dict[str, Any]):
    """
    Sends one loss-mock Discord message.

    Parameters:
    ----------
    payload : dict[str, Any]
        Generic loss-mock payload produced by the API monitor.

    Returns:
    -------
    None
        The coroutine sends a Discord message as a side effect.
    """
    channel_id = get_notification_channel_id()
    channel = bot.get_channel(channel_id)
    if channel is None:
        try:
            channel = await bot.fetch_channel(channel_id)
        except discord.NotFound as exc:
            raise RuntimeError(
                f"Discord notification channel {channel_id} was not found or is not visible to the bot. "
                "Run /set_notification_channel in the target channel and check bot permissions."
            ) from exc
    await channel.send(content=_loss_mock_content(payload), embed=_loss_mock_embed(payload))


def _live_game_content(payload: dict[str, Any]) -> str:
    """
    Builds the plain Discord message content for a live-game notification.

    Parameters:
    ----------
    payload : dict[str, Any]
        Generic live-game payload produced by the API monitor.

    Returns:
    -------
    str
        Discord message content.
    """
    player = payload.get("player", {})
    game = payload.get("game", {})
    riot_id = player.get("riot_id") or "Tracked player"
    queue_label = _queue_label(game.get("queue_id"))
    map_label = _map_label(game.get("map_id"))
    return f"Ranked game detected: {riot_id} entered {queue_label} on {map_label}."


def _live_game_embed(payload: dict[str, Any]) -> discord.Embed:
    """
    Builds the Discord embed for a live-game notification.

    Parameters:
    ----------
    payload : dict[str, Any]
        Generic live-game payload produced by the API monitor.

    Returns:
    -------
    discord.Embed
        Formatted Discord embed with player, game, and participant details.
    """
    player = payload.get("player", {})
    game = payload.get("game", {})
    participants = payload.get("participants", [])
    riot_id = player.get("riot_id") or "Unknown"
    queue_label = _queue_label(game.get("queue_id"))
    map_label = _map_label(game.get("map_id"))
    embed = discord.Embed(
        title="Ranked Game Started",
        description=f"**{riot_id}** is playing **{queue_label}** on **{map_label}**.",
        color=0x2ECC71,
    )
    embed.add_field(name="Player", value=riot_id, inline=True)
    embed.add_field(name="Region", value=str(player.get("platform_route") or "N/A").upper(), inline=True)
    embed.add_field(name="Game ID", value=str(game.get("game_id") or "N/A"), inline=True)
    embed.add_field(name="Queue", value=queue_label, inline=True)
    embed.add_field(name="Map", value=map_label, inline=True)
    embed.add_field(name="Blue Team", value=_team_participants_text(participants, 100), inline=False)
    embed.add_field(name="Red Team", value=_team_participants_text(participants, 200), inline=False)

    other_participants = _other_participants_text(participants)
    if other_participants:
        embed.add_field(name="Other Participants", value=other_participants, inline=False)

    embed.set_footer(text="League Drone live-game monitor")
    return embed


def _loss_mock_content(payload: dict[str, Any]) -> str:
    """
    Builds the plain Discord message content for a loss-mock notification.

    Parameters:
    ----------
    payload : dict[str, Any]
        Generic loss-mock payload produced by the API monitor.

    Returns:
    -------
    str
        Discord message content with a light roast.
    """
    player = payload.get("player", {})
    participant = payload.get("participant", {})
    riot_id = player.get("riot_id") or "Tracked player"
    champion = participant.get("champion_name") or "their champion"
    mentions = _loss_mock_mentions(payload)
    prefix = f"{mentions} " if mentions else ""
    return f"{riot_id} perdeu de {champion}. {prefix} lixo."


def _loss_mock_mentions(payload: dict[str, Any]) -> str:
    """
    Builds Discord user mentions for a loss-mock payload.

    Parameters:
    ----------
    payload : dict[str, Any]
        Generic loss-mock payload produced by the API monitor.

    Returns:
    -------
    str
        Space-separated Discord mentions such as <@123>, or an empty string
        when no Discord users are associated with the Riot account.
    """
    user_ids = _loss_mock_discord_user_ids(payload)
    return " ".join(f"<@{user_id}>" for user_id in user_ids)


def _loss_mock_discord_user_ids(payload: dict[str, Any]) -> list[str]:
    """
    Reads Discord user IDs associated with the loss-mock Riot account.

    Parameters:
    ----------
    payload : dict[str, Any]
        Generic loss-mock payload produced by the API monitor.

    Returns:
    -------
    list[str]
        Discord user IDs from the backend payload.
    """
    player = payload.get("player", {})
    return normalize_discord_user_ids(player.get("discord_user_ids", []))


def _loss_mock_embed(payload: dict[str, Any]) -> discord.Embed:
    """
    Builds the Discord embed for a loss-mock notification.

    Parameters:
    ----------
    payload : dict[str, Any]
        Generic loss-mock payload produced by the API monitor.

    Returns:
    -------
    discord.Embed
        Formatted Discord embed with the finished match result.
    """
    player = payload.get("player", {})
    game = payload.get("game", {})
    participant = payload.get("participant", {})
    riot_id = player.get("riot_id") or "Unknown"
    champion = participant.get("champion_name") or "Unknown champion"
    queue_label = _queue_label(game.get("queue_id"))
    map_label = _map_label(game.get("map_id"))
    kda = f"{participant.get('kills') or 0}/{participant.get('deaths') or 0}/{participant.get('assists') or 0}"

    embed = discord.Embed(
        title="Loss Detected",
        description=f"**{riot_id}** dropped one on **{champion}**.",
        color=0xE74C3C,
    )
    embed.add_field(name="Player", value=riot_id, inline=True)
    embed.add_field(name="Champion", value=champion, inline=True)
    embed.add_field(name="KDA", value=kda, inline=True)
    embed.add_field(name="Queue", value=queue_label, inline=True)
    embed.add_field(name="Map", value=map_label, inline=True)
    embed.add_field(name="Duration", value=_duration_label(game.get("game_duration_seconds")), inline=True)
    embed.add_field(name="Game ID", value=str(game.get("game_id") or "N/A"), inline=True)
    mentions = _loss_mock_mentions(payload)
    if mentions:
        embed.add_field(name="Discord", value=mentions, inline=False)
    embed.set_footer(text="League Drone loss review department")
    return embed


def _participants_text(participants: list[dict[str, Any]]) -> str:
    """
    Formats active-game participants for a Discord embed.

    Parameters:
    ----------
    participants : list[dict[str, Any]]
        Participant payloads from the live-game monitor.

    Returns:
    -------
    str
        Newline-separated participant labels trimmed for Discord limits.
    """
    return _trim_field_value("\n".join(_participant_line(participant) for participant in participants[:10]))


def _team_participants_text(participants: list[dict[str, Any]], team_id: int) -> str:
    """
    Formats one active-game team for a Discord embed field.

    Parameters:
    ----------
    participants : list[dict[str, Any]]
        Participant payloads from the live-game monitor.
    team_id : int
        Riot team ID to render, usually 100 for blue side or 200 for red side.

    Returns:
    -------
    str
        Newline-separated champion and player labels for one team.
    """
    team_participants = _ordered_team_participants(participants, team_id)
    text = "\n".join(_participant_line(participant) for participant in team_participants)
    return _trim_field_value(text)


def _ordered_team_participants(participants: list[dict[str, Any]], team_id: int) -> list[dict[str, Any]]:
    """
    Orders one team's participants by League lane order when role data exists.

    Parameters:
    ----------
    participants : list[dict[str, Any]]
        Participant payloads from the live-game monitor.
    team_id : int
        Riot team ID to render, usually 100 for blue side or 200 for red side.

    Returns:
    -------
    list[dict[str, Any]]
        Team participants ordered Top, Jungle, Mid, ADC, Support when possible,
        otherwise preserving Riot's original participant order.
    """
    indexed_participants = [
        (index, participant)
        for index, participant in enumerate(participants)
        if _int_or_none(participant.get("team_id")) == team_id
    ]
    if not any(_participant_role_order(participant) is not None for _index, participant in indexed_participants):
        return [participant for _index, participant in indexed_participants]
    return [
        participant
        for _index, participant in sorted(
            indexed_participants,
            key=_participant_order_key,
        )
    ]


def _participant_order_key(indexed_participant: tuple[int, dict[str, Any]]) -> tuple[int, int]:
    """
    Builds a stable sort key for role-aware team ordering.

    Parameters:
    ----------
    indexed_participant : tuple[int, dict[str, Any]]
        Original participant index and participant payload.

    Returns:
    -------
    tuple[int, int]
        Role order followed by original Riot payload index.
    """
    index, participant = indexed_participant
    role_order = _participant_role_order(participant)
    return (role_order if role_order is not None else 99, index)


def _other_participants_text(participants: list[dict[str, Any]]) -> str:
    """
    Formats participants without a standard Summoner's Rift team ID.

    Parameters:
    ----------
    participants : list[dict[str, Any]]
        Participant payloads from the live-game monitor.

    Returns:
    -------
    str
        Newline-separated participant labels, or an empty string when all
        participants belong to blue or red team.
    """
    other_participants = [
        participant
        for participant in participants
        if _int_or_none(participant.get("team_id")) not in {100, 200}
    ]
    if not other_participants:
        return ""
    return _trim_field_value("\n".join(_participant_line(participant) for participant in other_participants))


def _participant_line(participant: dict[str, Any]) -> str:
    """
    Builds one champion/player line for a Discord embed field.

    Parameters:
    ----------
    participant : dict[str, Any]
        Participant payload from the live-game monitor.

    Returns:
    -------
    str
        Markdown-formatted participant label.
    """
    champion_name = participant.get("champion_name")
    if not champion_name:
        champion_id = _int_or_none(participant.get("champion_id"))
        champion_name = f"Champion {champion_id}" if champion_id is not None else "Unknown champion"
    role_label = _participant_role_label(participant)
    prefix = f"`{role_label}` " if role_label else ""
    return f"{prefix}**{champion_name}** - {_participant_riot_id(participant)}"


def _participant_role_order(participant: dict[str, Any]) -> int | None:
    """
    Reads a participant's lane order from available Riot role fields.

    Parameters:
    ----------
    participant : dict[str, Any]
        Participant payload from the live-game monitor.

    Returns:
    -------
    int | None
        Zero-based lane order where Top is 0 and Support is 4, or None when the
        live-game payload does not expose lane information.
    """
    for key in ("team_position", "individual_position", "lane", "role"):
        order = _role_order_value(participant.get(key))
        if order is not None:
            return order
    return None


def _participant_role_label(participant: dict[str, Any]) -> str | None:
    """
    Builds a short lane label for a participant when role data exists.

    Parameters:
    ----------
    participant : dict[str, Any]
        Participant payload from the live-game monitor.

    Returns:
    -------
    str | None
        TOP, JNG, MID, ADC, or SUP when known; otherwise None.
    """
    role_order = _participant_role_order(participant)
    if role_order is None:
        return None
    return ROLE_LABELS.get(role_order)


def _role_order_value(value: Any) -> int | None:
    """
    Converts one Riot lane or role value into lane order.

    Parameters:
    ----------
    value : Any
        Riot lane, team position, individual position, or role value.

    Returns:
    -------
    int | None
        Lane order for Top, Jungle, Mid, ADC, Support; otherwise None.
    """
    if value is None:
        return None
    normalized = str(value).strip().upper()
    return ROLE_ORDER.get(normalized)


def _participant_riot_id(participant: dict[str, Any]) -> str:
    """
    Builds a Riot ID label for an active-game participant.

    Parameters:
    ----------
    participant : dict[str, Any]
        Participant payload from the live-game monitor.

    Returns:
    -------
    str
        Riot ID when available, otherwise a summoner-name fallback.
    """
    game_name = participant.get("riot_id_game_name") or participant.get("summoner_name") or "Unknown player"
    tag_line = participant.get("riot_id_tagline")
    return f"{game_name}#{tag_line}" if tag_line else game_name


def _queue_label(queue_id: Any) -> str:
    """
    Converts a Riot queue ID into a readable Discord label.

    Parameters:
    ----------
    queue_id : Any
        Riot queue ID from the live-game payload.

    Returns:
    -------
    str
        Human-readable queue label with a defensive fallback.
    """
    safe_queue_id = _int_or_none(queue_id)
    if safe_queue_id is None:
        return "Unknown queue"
    return QUEUE_NAMES.get(safe_queue_id, f"Queue {safe_queue_id}")


def _map_label(map_id: Any) -> str:
    """
    Converts a Riot map ID into a readable Discord label.

    Parameters:
    ----------
    map_id : Any
        Riot map ID from the live-game payload.

    Returns:
    -------
    str
        Human-readable map label with a defensive fallback.
    """
    safe_map_id = _int_or_none(map_id)
    if safe_map_id is None:
        return "Unknown map"
    return MAP_NAMES.get(safe_map_id, f"Map {safe_map_id}")


def _duration_label(duration_seconds: Any) -> str:
    """
    Formats a match duration for Discord display.

    Parameters:
    ----------
    duration_seconds : Any
        Match duration in seconds.

    Returns:
    -------
    str
        Human-readable duration such as 31:04, or N/A when absent.
    """
    safe_duration = _int_or_none(duration_seconds)
    if safe_duration is None:
        return "N/A"
    minutes, seconds = divmod(max(safe_duration, 0), 60)
    return f"{minutes}:{seconds:02d}"


def _int_or_none(value: Any) -> int | None:
    """
    Safely converts a primitive value into an integer.

    Parameters:
    ----------
    value : Any
        Value that may contain an integer.

    Returns:
    -------
    int | None
        Parsed integer, or None when parsing fails.
    """
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _trim_field_value(value: str) -> str:
    """
    Trims a Discord embed field value to the supported length.

    Parameters:
    ----------
    value : str
        Raw field value.

    Returns:
    -------
    str
        Non-empty value no longer than Discord's 1024-character field limit.
    """
    text = value.strip() or "No participant data."
    if len(text) <= 1024:
        return text
    return f"{text[:1020].rstrip()}..."


def _run_monitor_once():
    """
    Runs one live-game monitor pass from a bot command.

    Parameters:
    ----------
    None

    Returns:
    -------
    Any
        Monitor result object returned by the API monitor service.
    """
    from app.services.monitoramento_service import get_live_game_monitor

    return get_live_game_monitor().run_once()


def _monitor_result_message(result: Any) -> str:
    """
    Formats one live-game monitor result for a Discord command response.

    Parameters:
    ----------
    result : Any
        Monitor result object with checked player and notification counters.

    Returns:
    -------
    str
        Human-readable Discord command response.
    """
    errors = getattr(result, "errors", []) or []
    message = (
        "Live-game check finished.\n"
        f"Checked players: {getattr(result, 'checked_players', 0)}\n"
        f"Players in game: {getattr(result, 'in_game_players', 0)}\n"
        f"Notifications sent: {getattr(result, 'notifications_sent', 0)}\n"
        f"Notifications skipped: {getattr(result, 'notifications_skipped', 0)}\n"
        f"Loss mocks sent: {getattr(result, 'loss_mock_notifications_sent', 0)}\n"
        f"Loss mocks skipped: {getattr(result, 'loss_mock_notifications_skipped', 0)}"
    )
    if errors:
        error_text = "\n".join(str(error) for error in errors[:3])
        message = f"{message}\nErrors:\n{error_text}"
    return message[:1900]


def _reset_notification_message(reset_result: Any, monitor_result: Any) -> str:
    """
    Formats the Discord response for a reset-and-check notification command.

    Parameters:
    ----------
    reset_result : Any
        Reset result returned by the backend monitor service.
    monitor_result : Any
        Monitor result returned after forcing a live-game check.

    Returns:
    -------
    str
        Human-readable Discord command response.
    """
    game_ids = getattr(reset_result, "game_ids", []) or []
    reset_count = getattr(reset_result, "reset_count", 0)
    riot_id = getattr(reset_result, "riot_id", "tracked player")
    if reset_count:
        reset_text = f"Reset {reset_count} notification record for {riot_id}: {', '.join(game_ids)}."
    else:
        reset_text = f"No previous notification record was found for {riot_id}."
    return f"{reset_text}\n{_monitor_result_message(monitor_result)}"[:1900]


def collect_debug_state() -> dict[str, Any]:
    """
    Collects local bot, backend, player, and notification state for debugging.

    Parameters:
    ----------
    None

    Returns:
    -------
    dict[str, Any]
        Snapshot of non-secret local state. API keys, bot tokens, and raw
        database URLs are represented only as configured/not-configured flags.
    """
    from sqlalchemy import func, select

    from app.database import SessionLocal
    from app.models.jogador import Jogador
    from app.models.monitoramento import JogoAoVivoNotificacao
    from app.models.partida import Partida
    from app.settings import (
        get_database_url,
        get_discord_bot_autostart_enabled,
        get_discord_bot_notifications_enabled,
        get_live_game_monitor_enabled,
        get_live_game_monitor_interval_seconds,
        get_live_game_notify_queue_ids,
        get_riot_api_key,
    )

    snapshot: dict[str, Any] = {
        "settings": {
            "database_kind": _database_kind(get_database_url()),
            "riot_api_key_configured": bool(get_riot_api_key()),
            "discord_bot_token_configured": bool(DISCORD_BOT_TOKEN),
            "discord_server_id": DISCORD_SERVER_ID,
            "notification_channel_id": get_notification_channel_id() or None,
            "bot_config_file": str(BOT_CONFIG_FILE),
            "bot_ready": _ready_event.is_set(),
            "bot_thread_alive": _bot_thread is not None and _bot_thread.is_alive(),
            "monitor_enabled": get_live_game_monitor_enabled(),
            "monitor_interval_seconds": get_live_game_monitor_interval_seconds(),
            "notify_queue_ids": sorted(get_live_game_notify_queue_ids()),
            "bot_autostart_enabled": get_discord_bot_autostart_enabled(),
            "bot_notifications_enabled": get_discord_bot_notifications_enabled(),
        },
        "backend_players": [],
        "backend_error": None,
    }

    try:
        with SessionLocal() as db:
            match_counts = dict(
                db.execute(select(Partida.jogador_id, func.count(Partida.id)).group_by(Partida.jogador_id)).all()
            )
            notification_counts = dict(
                db.execute(
                    select(JogoAoVivoNotificacao.jogador_id, func.count(JogoAoVivoNotificacao.id)).group_by(
                        JogoAoVivoNotificacao.jogador_id
                    )
                ).all()
            )
            jogadores = db.scalars(select(Jogador).order_by(Jogador.id)).all()
            for jogador in jogadores:
                latest_notification = db.scalars(
                    select(JogoAoVivoNotificacao)
                    .where(JogoAoVivoNotificacao.jogador_id == jogador.id)
                    .order_by(JogoAoVivoNotificacao.detected_at.desc(), JogoAoVivoNotificacao.id.desc())
                    .limit(1)
                ).first()
                snapshot["backend_players"].append(
                    {
                        "id": jogador.id,
                        "riot_id": f"{jogador.game_name}#{jogador.tag_line}",
                        "platform_route": jogador.platform_route,
                        "regional_route": jogador.regional_route,
                        "mock_on_loss": jogador.mock_on_loss,
                        "discord_user_ids": normalize_discord_user_ids(jogador.discord_user_ids or []),
                        "summoner_level": jogador.summoner_level,
                        "matches_count": int(match_counts.get(jogador.id, 0)),
                        "notifications_count": int(notification_counts.get(jogador.id, 0)),
                        "latest_notification": _notification_debug_payload(latest_notification),
                    }
                )
    except Exception as exc:
        snapshot["backend_error"] = str(exc)

    return snapshot


def format_debug_state(snapshot: dict[str, Any]) -> list[str]:
    """
    Formats a debug-state snapshot into Discord-safe message chunks.

    Parameters:
    ----------
    snapshot : dict[str, Any]
        Snapshot returned by collect_debug_state.

    Returns:
    -------
    list[str]
        One or more message chunks, each sized for Discord responses.
    """
    settings = snapshot.get("settings", {})
    lines = [
        "League Drone state",
        "",
        "Settings",
        f"- Database: {settings.get('database_kind')}",
        f"- Riot API key configured: {_yes_no(settings.get('riot_api_key_configured'))}",
        f"- Discord bot token configured: {_yes_no(settings.get('discord_bot_token_configured'))}",
        f"- Discord server ID: {settings.get('discord_server_id')}",
        f"- Notification channel ID: {settings.get('notification_channel_id') or 'not configured'}",
        f"- Bot config file: {settings.get('bot_config_file')}",
        f"- Bot ready/thread alive: {_yes_no(settings.get('bot_ready'))}/{_yes_no(settings.get('bot_thread_alive'))}",
        f"- Monitor enabled: {_yes_no(settings.get('monitor_enabled'))}",
        f"- Monitor interval: {settings.get('monitor_interval_seconds')}s",
        f"- Notify queues: {', '.join(str(queue_id) for queue_id in settings.get('notify_queue_ids', [])) or '-'}",
        f"- Bot autostart/notifications: {_yes_no(settings.get('bot_autostart_enabled'))}/{_yes_no(settings.get('bot_notifications_enabled'))}",
    ]

    lines.extend(["", f"Backend players ({len(snapshot.get('backend_players', []))})"])
    if snapshot.get("backend_error"):
        lines.append(f"- backend read failed: {snapshot['backend_error']}")
    elif snapshot.get("backend_players"):
        for player in snapshot["backend_players"]:
            latest = player.get("latest_notification") or {}
            lines.append(
                "- "
                f"#{player.get('id')} {player.get('riot_id')} ({str(player.get('platform_route') or '').upper()}), "
                f"lvl={player.get('summoner_level') or '-'}, "
                f"matches={player.get('matches_count')}, notifications={player.get('notifications_count')}, "
                f"mock_on_loss={_yes_no(player.get('mock_on_loss'))}, "
                f"discord={_format_debug_user_ids(player.get('discord_user_ids', []))}"
            )
            if latest:
                lines.append(
                    "  latest notification: "
                    f"game={latest.get('game_id')}, status={latest.get('status')}, "
                    f"loss={latest.get('loss_mock_status')}, targets={_format_debug_user_ids(latest.get('delivered_targets', []))}"
                )
    else:
        lines.append("- empty")

    return _chunk_lines(lines)


def _database_kind(database_url: str) -> str:
    """
    Returns a non-secret database kind label for debug output.

    Parameters:
    ----------
    database_url : str
        Configured SQLAlchemy database URL.

    Returns:
    -------
    str
        sqlite, postgres, or other.
    """
    if database_url.startswith("sqlite"):
        return "sqlite"
    if database_url.startswith(("postgresql", "postgres")):
        return "postgres"
    return "other"


def _notification_debug_payload(notificacao: Any) -> dict[str, Any] | None:
    """
    Converts one notification row into a compact debug payload.

    Parameters:
    ----------
    notificacao : Any
        JogoAoVivoNotificacao row or None.

    Returns:
    -------
    dict[str, Any] | None
        Compact notification debug data, or None when no row exists.
    """
    if notificacao is None:
        return None
    return {
        "game_id": notificacao.game_id,
        "status": notificacao.status,
        "loss_mock_status": notificacao.loss_mock_status,
        "delivered_targets": notificacao.delivered_targets or [],
    }


def _format_debug_user_ids(user_ids: list[Any]) -> str:
    """
    Formats Discord user IDs without sending real pings.

    Parameters:
    ----------
    user_ids : list[Any]
        Discord user IDs or mention-like values.

    Returns:
    -------
    str
        Backticked mention strings, or a dash when empty.
    """
    normalized_ids = normalize_discord_user_ids(user_ids)
    if not normalized_ids:
        return "-"
    return ", ".join(f"`<@{user_id}>`" for user_id in normalized_ids)


def _yes_no(value: Any) -> str:
    """
    Formats a truthy value as yes or no.

    Parameters:
    ----------
    value : Any
        Value to format.

    Returns:
    -------
    str
        yes when truthy, otherwise no.
    """
    return "yes" if bool(value) else "no"


def _chunk_lines(lines: list[str], max_length: int = 1900) -> list[str]:
    """
    Splits line-oriented text into Discord-sized chunks.

    Parameters:
    ----------
    lines : list[str]
        Lines to split.
    max_length : int
        Maximum number of characters per chunk.

    Returns:
    -------
    list[str]
        Discord-safe message chunks.
    """
    chunks = []
    current_lines = []
    current_length = 0
    for line in lines:
        next_length = current_length + len(line) + 1
        if current_lines and next_length > max_length:
            chunks.append("\n".join(current_lines))
            current_lines = [line]
            current_length = len(line) + 1
            continue
        current_lines.append(line)
        current_length = next_length
    if current_lines:
        chunks.append("\n".join(current_lines))
    return chunks or ["No state available."]


def _run_bot():
    """
    Runs the Discord bot blocking loop.

    Parameters:
    ----------
    None

    Returns:
    -------
    None
        The function blocks until the bot is closed.
    """
    bot.run(DISCORD_BOT_TOKEN)


@bot.event
async def on_ready():
    """
    Synchronizes slash commands when the Discord bot connects.

    Parameters:
    ----------
    None

    Returns:
    -------
    None
        The event handler marks the bot ready as a side effect.
    """
    await bot.tree.sync(guild=guild)
    _ready_event.set()
    print(f"Logged in as {bot.user}")


@bot.tree.command(name="add_player", description="Add or refresh a backend tracked player", guild=guild)
@app_commands.describe(
    game_name="Player game name",
    tag_line="Player tag line",
    discord_user="Discord user to mention when this Riot account loses",
    platform_route="Player platform route, like br1",
    mock_on_loss="Send a playful notification when this player loses a detected ranked game",
)
async def add_player(
    interaction: discord.Interaction,
    game_name: str,
    tag_line: str,
    discord_user: discord.User | None = None,
    platform_route: str = "br1",
    mock_on_loss: bool = False,
):
    """
    Adds or refreshes one Riot ID in the backend database.

    Parameters:
    ----------
    interaction : discord.Interaction
        Discord slash-command interaction.
    game_name : str
        Riot ID game name.
    tag_line : str
        Riot ID tag line.
    discord_user : discord.User | None
        Optional Discord user to associate with this Riot account.
    platform_route : str
        Riot platform route.
    mock_on_loss : bool
        Whether this player should receive playful loss notifications.

    Returns:
    -------
    None
        The function responds to the Discord interaction as a side effect.
    """
    game_name = game_name.strip()
    tag_line = tag_line.strip()
    platform_route = platform_route.strip().lower()

    await interaction.response.defer(ephemeral=True, thinking=True)
    try:
        jogador = await asyncio.to_thread(sync_backend_player, game_name, tag_line, platform_route, mock_on_loss)
    except Exception as exc:
        await interaction.followup.send(f"Could not add {game_name}#{tag_line} ({platform_route}): {exc}", ephemeral=True)
        return

    backend_user_updated = False
    if discord_user is not None:
        backend_user_updated = update_backend_discord_user_link(
            game_name,
            tag_line,
            platform_route,
            discord_user.id,
            linked=True,
        )

    details = [f"backend player #{jogador.id} synced"]
    if mock_on_loss:
        details.append("loss mock enabled")
    if backend_user_updated:
        details.append("backend Discord user updated")
    if discord_user is not None:
        details.append(f"mention target: {discord_user.mention}")
    await interaction.followup.send(
        f"Added {game_name}#{tag_line} ({platform_route}): {', '.join(details)}.",
        ephemeral=True,
    )


@bot.tree.command(name="delete_player", description="Delete a player and local collected data", guild=guild)
@app_commands.describe(
    game_name="Player game name",
    tag_line="Player tag line",
    platform_route="Player platform route, like br1",
)
async def delete_player(
    interaction: discord.Interaction,
    game_name: str,
    tag_line: str,
    platform_route: str = "br1",
):
    """
    Deletes one Riot ID from the backend database.

    Parameters:
    ----------
    interaction : discord.Interaction
        Discord slash-command interaction.
    game_name : str
        Riot ID game name.
    tag_line : str
        Riot ID tag line.
    platform_route : str
        Riot platform route.

    Returns:
    -------
    None
        The function updates the backend database and responds to Discord.
    """
    await interaction.response.defer(ephemeral=True, thinking=True)
    game_name = game_name.strip()
    tag_line = tag_line.strip()
    platform_route = platform_route.strip().lower()

    backend_error = None
    try:
        backend_deleted = await asyncio.to_thread(delete_backend_player, game_name, tag_line, platform_route)
    except Exception as exc:
        backend_deleted = False
        backend_error = str(exc)

    details = []
    if backend_deleted:
        details.append("backend data removed")
    if backend_error is not None:
        details.append(f"backend delete failed: {backend_error}")
    if not details:
        details.append("player was not found in the backend database")

    await interaction.followup.send(
        f"Delete result for {game_name}#{tag_line} ({platform_route}): {', '.join(details)}.",
        ephemeral=True,
    )


@bot.tree.command(name="link_user", description="Link a Discord user to a Riot account for loss mentions", guild=guild)
@app_commands.describe(
    game_name="Player game name",
    tag_line="Player tag line",
    discord_user="Discord user to mention when this Riot account loses",
    platform_route="Player platform route, like br1",
    enable_loss_mock="Enable loss notifications for this Riot account",
)
async def link_user(
    interaction: discord.Interaction,
    game_name: str,
    tag_line: str,
    discord_user: discord.User,
    platform_route: str = "br1",
    enable_loss_mock: bool = True,
):
    """
    Associates one Discord user with one Riot account for loss mentions.

    Parameters:
    ----------
    interaction : discord.Interaction
        Discord slash-command interaction.
    game_name : str
        Riot ID game name.
    tag_line : str
        Riot ID tag line.
    discord_user : discord.User
        Discord user to mention in loss-mock notifications.
    platform_route : str
        Riot platform route.
    enable_loss_mock : bool
        Whether to enable loss-mock notifications while linking.

    Returns:
    -------
    None
        The function updates the backend database and responds to Discord.
    """
    game_name = game_name.strip()
    tag_line = tag_line.strip()
    platform_route = platform_route.strip().lower()

    backend_updated = update_backend_discord_user_link(
        game_name,
        tag_line,
        platform_route,
        discord_user.id,
        linked=True,
        enable_loss_mock=enable_loss_mock,
    )

    details = []
    if backend_updated:
        details.append("backend player updated")
    if enable_loss_mock and backend_updated:
        details.append("loss mock enabled")
    if not details:
        details.append("player was not found in the backend database; sync it in the dashboard first")

    await interaction.response.send_message(
        f"Linked {discord_user.mention} to {game_name}#{tag_line} ({platform_route}): {', '.join(details)}.",
        ephemeral=True,
    )


@bot.tree.command(name="unlink_user", description="Unlink a Discord user from a Riot account", guild=guild)
@app_commands.describe(
    game_name="Player game name",
    tag_line="Player tag line",
    discord_user="Discord user to stop mentioning for this Riot account",
    platform_route="Player platform route, like br1",
)
async def unlink_user(
    interaction: discord.Interaction,
    game_name: str,
    tag_line: str,
    discord_user: discord.User,
    platform_route: str = "br1",
):
    """
    Removes one Discord user association from one Riot account.

    Parameters:
    ----------
    interaction : discord.Interaction
        Discord slash-command interaction.
    game_name : str
        Riot ID game name.
    tag_line : str
        Riot ID tag line.
    discord_user : discord.User
        Discord user to remove from loss-mock notifications.
    platform_route : str
        Riot platform route.

    Returns:
    -------
    None
        The function updates the backend database and responds to Discord.
    """
    game_name = game_name.strip()
    tag_line = tag_line.strip()
    platform_route = platform_route.strip().lower()

    backend_updated = update_backend_discord_user_link(
        game_name,
        tag_line,
        platform_route,
        discord_user.id,
        linked=False,
    )

    details = []
    if backend_updated:
        details.append("backend player updated")
    if not details:
        details.append("player was not found in the backend database")

    await interaction.response.send_message(
        f"Unlinked {discord_user.mention} from {game_name}#{tag_line} ({platform_route}): {', '.join(details)}.",
        ephemeral=True,
    )


@bot.tree.command(name="set_loss_mock", description="Toggle playful loss notifications for a player", guild=guild)
@app_commands.describe(
    game_name="Player game name",
    tag_line="Player tag line",
    enabled="Whether loss-mock notifications should be enabled",
    platform_route="Player platform route, like br1",
)
async def set_loss_mock(
    interaction: discord.Interaction,
    game_name: str,
    tag_line: str,
    enabled: bool,
    platform_route: str = "br1",
):
    """
    Toggles loss-mock notifications for one tracked Riot ID.

    Parameters:
    ----------
    interaction : discord.Interaction
        Discord slash-command interaction.
    game_name : str
        Riot ID game name.
    tag_line : str
        Riot ID tag line.
    enabled : bool
        Whether loss-mock notifications should be enabled.
    platform_route : str
        Riot platform route.

    Returns:
    -------
    None
        The function updates the backend database and responds to Discord.
    """
    game_name = game_name.strip()
    tag_line = tag_line.strip()
    platform_route = platform_route.strip().lower()

    backend_updated = update_backend_loss_mock(game_name, tag_line, platform_route, enabled)
    state_label = "enabled" if enabled else "disabled"
    details = []
    if backend_updated:
        details.append("backend player updated")
    if not details:
        details.append("player was not found in the backend database; sync it in the dashboard first")

    await interaction.response.send_message(
        f"Loss mock {state_label} for {game_name}#{tag_line} ({platform_route}): {', '.join(details)}.",
        ephemeral=True,
    )


@bot.tree.command(name="check_live_games", description="Force a live-game check for all tracked players", guild=guild)
async def check_live_games(interaction: discord.Interaction):
    """
    Forces the API monitor to check all tracked players immediately.

    Parameters:
    ----------
    interaction : discord.Interaction
        Discord slash-command interaction.

    Returns:
    -------
    None
        The function responds to the Discord interaction as a side effect.
    """
    await interaction.response.defer(ephemeral=True, thinking=True)
    try:
        result = await asyncio.to_thread(_run_monitor_once)
    except Exception as exc:
        await interaction.followup.send(f"Live-game check failed: {exc}", ephemeral=True)
        return
    await interaction.followup.send(_monitor_result_message(result), ephemeral=True)


@bot.tree.command(name="print_state", description="Print local bot, player, and monitor state", guild=guild)
async def print_state(interaction: discord.Interaction):
    """
    Prints local bot, backend, players, Discord links, and monitor settings.

    Parameters:
    ----------
    interaction : discord.Interaction
        Discord slash-command interaction.

    Returns:
    -------
    None
        The function responds to Discord with state chunks as a side effect.
    """
    await interaction.response.defer(ephemeral=True, thinking=True)
    try:
        chunks = await asyncio.to_thread(lambda: format_debug_state(collect_debug_state()))
    except Exception as exc:
        await interaction.followup.send(f"State print failed: {exc}", ephemeral=True)
        return

    for index, chunk in enumerate(chunks):
        prefix = "" if len(chunks) == 1 else f"Part {index + 1}/{len(chunks)}\n"
        await interaction.followup.send(f"{prefix}{chunk}", ephemeral=True)


@bot.tree.command(name="delete_notification", description="Reset a player notification and force a new check", guild=guild)
@app_commands.describe(
    game_name="Player game name",
    tag_line="Player tag line",
    platform_route="Player platform route, like br1",
    game_id="Optional Riot game ID to reset; latest notification is used when empty",
)
async def delete_notification(
    interaction: discord.Interaction,
    game_name: str,
    tag_line: str,
    platform_route: str = "br1",
    game_id: str | None = None,
):
    """
    Resets one player's stored notification and immediately runs the monitor.

    Parameters:
    ----------
    interaction : discord.Interaction
        Discord slash-command interaction.
    game_name : str
        Riot ID game name.
    tag_line : str
        Riot ID tag line.
    platform_route : str
        Riot platform route.
    game_id : str | None
        Optional Riot game ID. When omitted, the latest notification is reset.

    Returns:
    -------
    None
        The function updates local delivery state and responds to Discord.
    """
    await interaction.response.defer(ephemeral=True, thinking=True)
    game_name = game_name.strip()
    tag_line = tag_line.strip()
    platform_route = platform_route.strip().lower()
    game_id = game_id.strip() if game_id is not None and game_id.strip() else None

    try:
        reset_result = await asyncio.to_thread(
            reset_backend_live_notification,
            game_name,
            tag_line,
            platform_route,
            game_id,
        )
        monitor_result = await asyncio.to_thread(_run_monitor_once)
    except Exception as exc:
        await interaction.followup.send(f"Notification reset failed: {exc}", ephemeral=True)
        return
    await interaction.followup.send(_reset_notification_message(reset_result, monitor_result), ephemeral=True)


@bot.tree.command(name="set_notification_channel", description="Use this channel for ranked-game notifications", guild=guild)
async def set_notification_channel(interaction: discord.Interaction):
    """
    Saves the current Discord channel as the notification target.

    Parameters:
    ----------
    interaction : discord.Interaction
        Discord slash-command interaction.

    Returns:
    -------
    None
        The function saves bot configuration and responds to Discord.
    """
    channel = interaction.channel
    if channel is None:
        await interaction.response.send_message("I could not read this channel.", ephemeral=True)
        return

    config = load_bot_config()
    config["notification_channel_id"] = int(channel.id)
    save_bot_config(config)
    await interaction.response.send_message(
        f"Ranked-game notifications will be sent to {channel.mention}.",
        ephemeral=True,
    )


if __name__ == "__main__":
    _run_bot()
