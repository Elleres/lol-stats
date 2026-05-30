"""Background monitoring and Discord delivery for active League games."""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models.jogador import Jogador
from app.models.monitoramento import JogoAoVivoNotificacao
from app.services.jogador_service import obter_jogo_atual_jogador
from app.services.riot_api import RiotAPIClient, RiotAPIError, RiotDataProvider
from app.services.riot_snapshots import CurrentGameSnapshot, MatchSnapshot, ParticipantSnapshot
from app.settings import (
    get_discord_bot_notifications_enabled,
    get_discord_bot_token,
    get_discord_bot_notification_timeout_seconds,
    get_live_game_monitor_enabled,
    get_live_game_monitor_interval_seconds,
    get_live_game_notify_queue_ids,
)

LOGGER = logging.getLogger(__name__)
LOSS_MOCK_RECHECK_SECONDS = 90
DISCORD_BOT_TARGET_ID = "discord-bot"
LEGACY_DISCORD_BOT_TARGET_HASH = "a73dbaeaf36c5ec584074d946b9543d5126aad17316d79f1d6a59d38d041f174"


@dataclass(frozen=True)
class NotificationTarget:
    """Discord bot destination configured for live-game notifications."""

    target_id: str
    label: str
    kind: str = "discord_bot"


@dataclass
class NotificationDeliveryResult:
    """Result of sending one live-game Discord notification."""

    target: NotificationTarget
    delivered: bool
    status_code: int | None = None
    error: str | None = None


@dataclass
class MonitoramentoResultado:
    """Summary returned after one live-game monitor pass."""

    checked_players: int = 0
    in_game_players: int = 0
    notifications_sent: int = 0
    notifications_skipped: int = 0
    loss_mock_notifications_sent: int = 0
    loss_mock_notifications_skipped: int = 0
    errors: list[str] = field(default_factory=list)


@dataclass
class NotificacaoResetResultado:
    """Summary returned after resetting one player's stored live-game notification."""

    jogador_id: int
    riot_id: str
    game_ids: list[str] = field(default_factory=list)
    reset_count: int = 0


class LiveGameDiscordNotifier:
    """Sends active-game notifications through the embedded Discord bot."""

    def __init__(self, timeout_seconds: int | None = None) -> None:
        """
        Initializes the Discord bot notifier.

        Parameters:
        ----------
        timeout_seconds : int | None
            Optional bot send timeout. When omitted, the timeout is loaded from settings.

        Returns:
        -------
        None
            The constructor prepares Discord target metadata.
        """
        self.timeout_seconds = timeout_seconds or get_discord_bot_notification_timeout_seconds()
        self.targets = _discord_bot_targets()

    def notify_live_game(
        self,
        jogador: Jogador,
        current_game: CurrentGameSnapshot,
        targets: list[NotificationTarget] | None = None,
    ) -> list[NotificationDeliveryResult]:
        """
        Sends a live-game notification to each requested Discord target.

        Parameters:
        ----------
        jogador : Jogador
            Tracked player currently in game.
        current_game : CurrentGameSnapshot
            Active-game snapshot returned by Riot API.
        targets : list[NotificationTarget] | None
            Optional subset of configured targets that still need delivery.

        Returns:
        -------
        list[NotificationDeliveryResult]
            Delivery result for each attempted target.
        """
        selected_targets = targets if targets is not None else self.targets
        results: list[NotificationDeliveryResult] = []
        for target in selected_targets:
            results.append(self._notify_discord_bot(target, jogador, current_game))
        return results

    def notify_loss_mock(
        self,
        payload: dict[str, Any],
        targets: list[NotificationTarget] | None = None,
    ) -> list[NotificationDeliveryResult]:
        """
        Sends a playful loss notification to each requested Discord target.

        Parameters:
        ----------
        payload : dict[str, Any]
            Loss result payload built from a finished ranked match.
        targets : list[NotificationTarget] | None
            Optional subset of configured targets that should receive the message.

        Returns:
        -------
        list[NotificationDeliveryResult]
            Delivery result for each attempted target.
        """
        selected_targets = targets if targets is not None else self.targets
        results: list[NotificationDeliveryResult] = []
        for target in selected_targets:
            results.append(self._notify_discord_bot_loss_mock(target, payload))
        return results

    def _notify_discord_bot(
        self,
        target: NotificationTarget,
        jogador: Jogador,
        current_game: CurrentGameSnapshot,
    ) -> NotificationDeliveryResult:
        """
        Sends a live-game notification through the embedded Discord bot.

        Parameters:
        ----------
        target : NotificationTarget
            Internal Discord bot target metadata.
        jogador : Jogador
            Tracked player currently in game.
        current_game : CurrentGameSnapshot
            Active-game snapshot returned by Riot API.

        Returns:
        -------
        NotificationDeliveryResult
            Delivery result for the internal bot attempt.
        """
        from app.services.discord_bot_runner import notify_live_game_via_discord_bot

        try:
            notify_live_game_via_discord_bot(_generic_payload(jogador, current_game), self.timeout_seconds)
        except Exception as exc:
            return NotificationDeliveryResult(target=target, delivered=False, error=str(exc))
        return NotificationDeliveryResult(target=target, delivered=True)

    def _notify_discord_bot_loss_mock(
        self,
        target: NotificationTarget,
        payload: dict[str, Any],
    ) -> NotificationDeliveryResult:
        """
        Sends a loss-mock notification through the embedded Discord bot.

        Parameters:
        ----------
        target : NotificationTarget
            Internal Discord bot target metadata.
        payload : dict[str, Any]
            Loss result payload built from a finished ranked match.

        Returns:
        -------
        NotificationDeliveryResult
            Delivery result for the internal bot attempt.
        """
        from app.services.discord_bot_runner import notify_loss_mock_via_discord_bot

        try:
            notify_loss_mock_via_discord_bot(payload, self.timeout_seconds)
        except Exception as exc:
            return NotificationDeliveryResult(target=target, delivered=False, error=str(exc))
        return NotificationDeliveryResult(target=target, delivered=True)


class LiveGameMonitor:
    """Runs live-game checks in a lightweight background thread."""

    def __init__(self, interval_seconds: int | None = None) -> None:
        """
        Initializes the background monitor controller.

        Parameters:
        ----------
        interval_seconds : int | None
            Optional polling interval. When omitted, the value is loaded from settings.

        Returns:
        -------
        None
            The constructor prepares thread state but does not start monitoring.
        """
        self.interval_seconds = interval_seconds or get_live_game_monitor_interval_seconds()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self.last_run_at: datetime | None = None
        self.last_result: MonitoramentoResultado | None = None

    @property
    def running(self) -> bool:
        """
        Returns whether the monitor thread is currently alive.

        Parameters:
        ----------
        None

        Returns:
        -------
        bool
            True when the background thread is running.
        """
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> bool:
        """
        Starts the background monitor when enabled and not already running.

        Parameters:
        ----------
        None

        Returns:
        -------
        bool
            True when a new thread was started, otherwise False.
        """
        if not get_live_game_monitor_enabled() or self.running:
            return False
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run_loop, name="live-game-monitor", daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        """
        Stops the background monitor thread.

        Parameters:
        ----------
        None

        Returns:
        -------
        None
            The method signals the thread and waits briefly for shutdown.
        """
        self._stop_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=5)

    def run_once(self) -> MonitoramentoResultado:
        """
        Executes one live-game check pass immediately.

        Parameters:
        ----------
        None

        Returns:
        -------
        MonitoramentoResultado
            Summary of checked players, notifications, and errors.
        """
        with SessionLocal() as db:
            result = verificar_jogadores_em_jogo(db)
        self.last_run_at = datetime.now(UTC)
        self.last_result = result
        return result

    def status(self) -> dict[str, Any]:
        """
        Returns the monitor runtime status.

        Parameters:
        ----------
        None

        Returns:
        -------
        dict[str, Any]
            Enabled flag, running flag, interval, Discord target count, and last run summary.
        """
        return {
            "enabled": get_live_game_monitor_enabled(),
            "running": self.running,
            "interval_seconds": self.interval_seconds,
            "notification_target_count": len(LiveGameDiscordNotifier().targets),
            "last_run_at": self.last_run_at,
            "last_result": self.last_result,
        }

    def _run_loop(self) -> None:
        """
        Runs live-game checks until the monitor is stopped.

        Parameters:
        ----------
        None

        Returns:
        -------
        None
            The method exits after stop is requested.
        """
        while not self._stop_event.is_set():
            try:
                self.run_once()
            except Exception as exc:  # pragma: no cover - defensive guard for background thread survival.
                LOGGER.exception("Live-game monitor cycle failed: %s", exc)
            if self._stop_event.wait(self.interval_seconds):
                break


def verificar_jogadores_em_jogo(
    db: Session,
    riot_client: RiotDataProvider | None = None,
    notifier: LiveGameDiscordNotifier | None = None,
) -> MonitoramentoResultado:
    """
    Checks every tracked player and sends Discord alerts for new ranked live games.

    Only active games whose queue_id is configured in LIVE_GAME_NOTIFY_QUEUE_IDS
    trigger notifications. The default queue IDs are 420 and 440.

    Parameters:
    ----------
    db : Session
        Active SQLAlchemy database session.
    riot_client : RiotDataProvider | None
        Optional provider injected by tests or custom callers.
    notifier : LiveGameDiscordNotifier | None
        Optional Discord notifier injected by tests or custom callers.

    Returns:
    -------
    MonitoramentoResultado
        Summary with checked players, in-game detections, notifications, and errors.
    """
    resultado = MonitoramentoResultado()
    client = riot_client or RiotAPIClient()
    discord_notifier = notifier or LiveGameDiscordNotifier()
    jogadores = db.scalars(select(Jogador).order_by(Jogador.id)).all()
    active_game_keys: set[tuple[int, str]] = set()

    for jogador in jogadores:
        resultado.checked_players += 1
        try:
            current_game = obter_jogo_atual_jogador(db, jogador.id, client)
        except RiotAPIError as exc:
            resultado.errors.append(f"{_riot_id(jogador)}: {exc.status_code} {exc}")
            if exc.status_code == 401:
                break
            continue
        except ValueError as exc:
            resultado.errors.append(f"{_riot_id(jogador)}: {exc}")
            continue

        if current_game is None:
            continue

        resultado.in_game_players += 1
        active_game_keys.add((jogador.id, _game_key(current_game)))
        if not _should_notify_game(current_game):
            resultado.notifications_skipped += 1
            continue

        delivery = _registrar_e_notificar_jogo_ao_vivo(db, jogador, current_game, discord_notifier)
        resultado.notifications_sent += delivery.notifications_sent
        resultado.notifications_skipped += delivery.notifications_skipped
        if delivery.error is not None:
            resultado.errors.append(f"{_riot_id(jogador)}: {delivery.error}")

    loss_mock_delivery = _verificar_loss_mocks_pendentes(db, client, discord_notifier, active_game_keys)
    resultado.loss_mock_notifications_sent += loss_mock_delivery.notifications_sent
    resultado.loss_mock_notifications_skipped += loss_mock_delivery.notifications_skipped
    resultado.errors.extend(loss_mock_delivery.errors)

    db.commit()
    return resultado


def get_live_game_monitor() -> LiveGameMonitor:
    """
    Returns the singleton live-game monitor used by the FastAPI process.

    Parameters:
    ----------
    None

    Returns:
    -------
    LiveGameMonitor
        Process-local monitor instance.
    """
    return _LIVE_GAME_MONITOR


def start_live_game_monitor() -> bool:
    """
    Starts the process-local live-game monitor.

    Parameters:
    ----------
    None

    Returns:
    -------
    bool
        True when startup created a new background thread.
    """
    return _LIVE_GAME_MONITOR.start()


def stop_live_game_monitor() -> None:
    """
    Stops the process-local live-game monitor.

    Parameters:
    ----------
    None

    Returns:
    -------
    None
        The singleton monitor is asked to stop.
    """
    _LIVE_GAME_MONITOR.stop()


def resetar_entrega_notificacao_jogador(
    db: Session,
    jogador_id: int,
    game_id: str | None = None,
) -> NotificacaoResetResultado:
    """
    Clears stored live-game notification delivery state for one player.

    The function keeps loss-mock fields untouched so resetting a live-game
    notification does not break the later loss-result check for that match.

    Parameters:
    ----------
    db : Session
        Active SQLAlchemy database session.
    jogador_id : int
        Primary key of the tracked player.
    game_id : str | None
        Optional Riot game ID to reset. When omitted, only the latest
        notification for the player is reset.

    Returns:
    -------
    NotificacaoResetResultado
        Player and game IDs whose live delivery state was reset.
    """
    jogador = db.get(Jogador, jogador_id)
    if jogador is None:
        raise ValueError("Jogador não encontrado.")

    statement = select(JogoAoVivoNotificacao).where(JogoAoVivoNotificacao.jogador_id == jogador_id)
    if game_id is not None:
        statement = statement.where(JogoAoVivoNotificacao.game_id == str(game_id))
    else:
        statement = statement.order_by(
            JogoAoVivoNotificacao.detected_at.desc(),
            JogoAoVivoNotificacao.id.desc(),
        ).limit(1)

    notificacoes = list(db.scalars(statement).all())
    for notificacao in notificacoes:
        notificacao.status = "pending"
        notificacao.delivered_targets = []
        notificacao.failed_targets = []
        notificacao.last_error = None
        notificacao.notified_at = None

    db.commit()
    return NotificacaoResetResultado(
        jogador_id=jogador.id,
        riot_id=_riot_id(jogador),
        game_ids=[notificacao.game_id for notificacao in notificacoes],
        reset_count=len(notificacoes),
    )


@dataclass
class _RegistroEntrega:
    """Internal delivery summary for one live-game notification record."""

    notifications_sent: int = 0
    notifications_skipped: int = 0
    error: str | None = None


@dataclass
class _LossMockEntrega:
    """Internal delivery summary for pending loss-mock notifications."""

    notifications_sent: int = 0
    notifications_skipped: int = 0
    errors: list[str] = field(default_factory=list)


def _registrar_e_notificar_jogo_ao_vivo(
    db: Session,
    jogador: Jogador,
    current_game: CurrentGameSnapshot,
    notifier: LiveGameDiscordNotifier,
) -> _RegistroEntrega:
    """
    Stores a live-game detection and sends pending Discord notifications.

    Parameters:
    ----------
    db : Session
        Active SQLAlchemy database session.
    jogador : Jogador
        Tracked player currently in game.
    current_game : CurrentGameSnapshot
        Active-game snapshot returned by Riot API.
    notifier : LiveGameDiscordNotifier
        Discord notifier with configured targets.

    Returns:
    -------
    _RegistroEntrega
        Count of sent and skipped notifications.
    """
    game_id = _game_key(current_game)
    notificacao = db.scalars(
        select(JogoAoVivoNotificacao).where(
            JogoAoVivoNotificacao.jogador_id == jogador.id,
            JogoAoVivoNotificacao.game_id == game_id,
        )
    ).first()

    if notificacao is None:
        notificacao = JogoAoVivoNotificacao(
            jogador_id=jogador.id,
            game_id=game_id,
            platform_id=current_game.platform_id,
            status="pending",
            delivered_targets=[],
            failed_targets=[],
            raw_payload=_generic_payload(jogador, current_game),
            loss_mock_status="pending" if jogador.mock_on_loss else "disabled",
        )
        db.add(notificacao)
        db.flush()
    else:
        notificacao.platform_id = current_game.platform_id
        notificacao.raw_payload = _generic_payload(jogador, current_game)
        if jogador.mock_on_loss and notificacao.loss_mock_status == "disabled":
            notificacao.loss_mock_status = "pending"
        elif not jogador.mock_on_loss and notificacao.loss_mock_status == "pending":
            notificacao.loss_mock_status = "disabled"

    if not notifier.targets:
        notificacao.status = "sem_notificador"
        notificacao.last_error = "No Discord bot notification target configured."
        return _RegistroEntrega(
            notifications_skipped=1,
            error="No Discord bot notification target configured. Set DISCORD_NOTIFICATION_CHANNEL_ID and enable bot notifications.",
        )

    delivered_target_ids = _notification_target_ids(notificacao.delivered_targets or [])
    pending_targets = [target for target in notifier.targets if target.target_id not in delivered_target_ids]
    if not pending_targets:
        notificacao.status = "sent"
        return _RegistroEntrega(notifications_skipped=1)

    delivery_results = notifier.notify_live_game(jogador, current_game, pending_targets)
    sent_count = 0
    failed_target_ids = []
    last_error = None

    for result in delivery_results:
        if result.delivered:
            delivered_target_ids.add(result.target.target_id)
            sent_count += 1
        else:
            failed_target_ids.append(result.target.target_id)
            last_error = result.error or f"HTTP {result.status_code}"

    target_ids = {target.target_id for target in notifier.targets}
    notificacao.delivered_targets = sorted(delivered_target_ids)
    notificacao.failed_targets = sorted(failed_target_ids)
    notificacao.last_error = last_error
    if target_ids.issubset(delivered_target_ids):
        notificacao.status = "sent"
        notificacao.notified_at = datetime.now(UTC)
    elif sent_count > 0:
        notificacao.status = "partial"
    else:
        notificacao.status = "failed"

    return _RegistroEntrega(notifications_sent=sent_count, error=last_error if sent_count == 0 else None)


def _verificar_loss_mocks_pendentes(
    db: Session,
    riot_client: RiotDataProvider,
    notifier: LiveGameDiscordNotifier,
    active_game_keys: set[tuple[int, str]],
) -> _LossMockEntrega:
    """
    Checks finished detected games and sends opted-in loss-mock notifications.

    Parameters:
    ----------
    db : Session
        Active SQLAlchemy database session.
    riot_client : RiotDataProvider
        Riot data provider used to fetch finished match details.
    notifier : LiveGameDiscordNotifier
        Discord notifier with configured targets.
    active_game_keys : set[tuple[int, str]]
        Player/game pairs still active in the current monitor pass.

    Returns:
    -------
    _LossMockEntrega
        Counts and errors produced while processing pending loss notifications.
    """
    entrega = _LossMockEntrega()
    notificacoes = db.scalars(
        select(JogoAoVivoNotificacao)
        .where(JogoAoVivoNotificacao.loss_mock_status.in_(("pending", "failed", "no_target")))
        .order_by(JogoAoVivoNotificacao.detected_at)
        .limit(20)
    ).all()

    for notificacao in notificacoes:
        jogador = notificacao.jogador
        if (jogador.id, notificacao.game_id) in active_game_keys:
            entrega.notifications_skipped += 1
            continue
        if _loss_mock_checked_recently(notificacao):
            entrega.notifications_skipped += 1
            continue
        if not jogador.mock_on_loss:
            notificacao.loss_mock_status = "disabled"
            entrega.notifications_skipped += 1
            continue

        try:
            delivery = _verificar_loss_mock_notificacao(db, riot_client, notifier, notificacao)
        except RiotAPIError as exc:
            notificacao.loss_mock_checked_at = datetime.now(UTC)
            notificacao.loss_mock_check_count = (notificacao.loss_mock_check_count or 0) + 1
            notificacao.loss_mock_last_error = str(exc)[:512]
            if exc.status_code == 404:
                entrega.notifications_skipped += 1
                continue
            entrega.errors.append(f"{_riot_id(jogador)} loss mock: {exc.status_code} {exc}")
            if exc.status_code == 401:
                break
            continue
        except ValueError as exc:
            notificacao.loss_mock_status = "failed"
            notificacao.loss_mock_checked_at = datetime.now(UTC)
            notificacao.loss_mock_last_error = str(exc)[:512]
            entrega.errors.append(f"{_riot_id(jogador)} loss mock: {exc}")
            continue

        entrega.notifications_sent += delivery.notifications_sent
        entrega.notifications_skipped += delivery.notifications_skipped
        if delivery.error is not None:
            entrega.errors.append(f"{_riot_id(jogador)} loss mock: {delivery.error}")

    return entrega


def _verificar_loss_mock_notificacao(
    db: Session,
    riot_client: RiotDataProvider,
    notifier: LiveGameDiscordNotifier,
    notificacao: JogoAoVivoNotificacao,
) -> _RegistroEntrega:
    """
    Processes one pending loss-mock notification record.

    Parameters:
    ----------
    db : Session
        Active SQLAlchemy database session.
    riot_client : RiotDataProvider
        Riot data provider used to fetch finished match details.
    notifier : LiveGameDiscordNotifier
        Discord notifier with configured targets.
    notificacao : JogoAoVivoNotificacao
        Live-game notification record waiting for a finished match result.

    Returns:
    -------
    _RegistroEntrega
        Count of sent and skipped loss-mock notifications.
    """
    jogador = notificacao.jogador
    match_id = _match_id_from_notificacao(notificacao, jogador)
    match_snapshot = riot_client.get_match(match_id, jogador.platform_route)
    participant = match_snapshot.participant_by_puuid(jogador.puuid)
    payload = _loss_mock_payload(jogador, match_snapshot, participant)

    notificacao.loss_mock_checked_at = datetime.now(UTC)
    notificacao.loss_mock_check_count = (notificacao.loss_mock_check_count or 0) + 1
    notificacao.loss_mock_payload = payload

    if participant.win is True:
        notificacao.loss_mock_status = "won"
        notificacao.loss_mock_last_error = None
        return _RegistroEntrega(notifications_skipped=1)
    if participant.win is not False:
        notificacao.loss_mock_status = "pending"
        notificacao.loss_mock_last_error = "Finished match did not include a win/loss result."
        return _RegistroEntrega(notifications_skipped=1)
    if not notifier.targets:
        notificacao.loss_mock_status = "pending"
        notificacao.loss_mock_last_error = "No Discord bot notification target configured."
        return _RegistroEntrega(
            notifications_skipped=1,
            error="No Discord bot notification target configured. Set DISCORD_NOTIFICATION_CHANNEL_ID and enable bot notifications.",
        )

    delivery_results = notifier.notify_loss_mock(payload)
    sent_count = sum(1 for result in delivery_results if result.delivered)
    last_error = next((result.error or f"HTTP {result.status_code}" for result in delivery_results if not result.delivered), None)

    if sent_count > 0:
        notificacao.loss_mock_status = "sent"
        notificacao.loss_mock_notified_at = datetime.now(UTC)
        notificacao.loss_mock_last_error = last_error
        db.flush()
        return _RegistroEntrega(notifications_sent=sent_count)

    notificacao.loss_mock_status = "failed"
    notificacao.loss_mock_last_error = last_error
    return _RegistroEntrega(notifications_skipped=1, error=last_error)


def _should_notify_game(current_game: CurrentGameSnapshot) -> bool:
    """
    Checks whether one active game should trigger a notification.

    Parameters:
    ----------
    current_game : CurrentGameSnapshot
        Active-game snapshot returned by Riot API.

    Returns:
    -------
    bool
        True when the active game's queue ID is configured for notifications.
    """
    if current_game.queue_id is None:
        return False
    return current_game.queue_id in get_live_game_notify_queue_ids()


def _generic_payload(jogador: Jogador, current_game: CurrentGameSnapshot) -> dict[str, Any]:
    """
    Builds the generic Discord bot payload for a live-game detection.

    Parameters:
    ----------
    jogador : Jogador
        Tracked player currently in game.
    current_game : CurrentGameSnapshot
        Active-game snapshot returned by Riot API.

    Returns:
    -------
    dict[str, Any]
        JSON-compatible payload for bot consumers.
    """
    return {
        "event": "live_game_detected",
        "detected_at": datetime.now(UTC).isoformat(),
        "player": {
            "id": jogador.id,
            "puuid": jogador.puuid,
            "riot_id": _riot_id(jogador),
            "game_name": jogador.game_name,
            "tag_line": jogador.tag_line,
            "platform_route": jogador.platform_route,
            "regional_route": jogador.regional_route,
        },
        "game": {
            "game_id": current_game.game_id,
            "platform_id": current_game.platform_id,
            "game_mode": current_game.game_mode,
            "game_type": current_game.game_type,
            "map_id": current_game.map_id,
            "queue_id": current_game.queue_id,
            "game_start_timestamp_ms": current_game.game_start_timestamp_ms,
            "game_length_seconds": current_game.game_length_seconds,
        },
        "participants": [participant.to_storage() for participant in current_game.participants],
    }


def _loss_mock_payload(jogador: Jogador, match_snapshot: MatchSnapshot, participant: ParticipantSnapshot) -> dict[str, Any]:
    """
    Builds the generic payload for a playful loss notification.

    Parameters:
    ----------
    jogador : Jogador
        Tracked player who opted into loss-mock notifications.
    match_snapshot : MatchSnapshot
        Finished match snapshot returned by Riot API.
    participant : ParticipantSnapshot
        Match participant row for the tracked player.

    Returns:
    -------
    dict[str, Any]
        JSON-compatible payload for bot consumers.
    """
    return {
        "event": "loss_mock",
        "detected_at": datetime.now(UTC).isoformat(),
        "player": {
            "id": jogador.id,
            "puuid": jogador.puuid,
            "riot_id": _riot_id(jogador),
            "game_name": jogador.game_name,
            "tag_line": jogador.tag_line,
            "platform_route": jogador.platform_route,
            "regional_route": jogador.regional_route,
            "mock_on_loss": jogador.mock_on_loss,
            "discord_user_ids": jogador.discord_user_ids or [],
        },
        "game": {
            "match_id": match_snapshot.match_id,
            "game_id": match_snapshot.game_id,
            "platform_id": match_snapshot.platform_id,
            "game_mode": match_snapshot.game_mode,
            "game_type": match_snapshot.game_type,
            "map_id": match_snapshot.map_id,
            "queue_id": match_snapshot.queue_id,
            "game_start_timestamp_ms": match_snapshot.game_start_timestamp_ms,
            "game_end_timestamp_ms": match_snapshot.game_end_timestamp_ms,
            "game_duration_seconds": match_snapshot.game_duration_seconds,
        },
        "participant": {
            "participant_id": participant.participant_id,
            "puuid": participant.puuid,
            "riot_id_game_name": participant.riot_id_game_name,
            "riot_id_tagline": participant.riot_id_tagline,
            "summoner_name": participant.summoner_name,
            "team_id": participant.team_id,
            "team_position": participant.team_position,
            "individual_position": participant.individual_position,
            "lane": participant.lane,
            "role": participant.role,
            "champion_id": participant.champion_id,
            "champion_name": participant.champion_name,
            "kills": participant.kills,
            "deaths": participant.deaths,
            "assists": participant.assists,
            "win": participant.win,
            "total_minions_killed": participant.total_minions_killed,
            "neutral_minions_killed": participant.neutral_minions_killed,
            "vision_score": participant.vision_score,
        },
    }


def _discord_bot_targets() -> list[NotificationTarget]:
    """
    Builds notification targets for the embedded Discord bot.

    Parameters:
    ----------
    None

    Returns:
    -------
    list[NotificationTarget]
        One internal target when bot notifications are configured.
    """
    if not get_discord_bot_notifications_enabled() or not get_discord_bot_token():
        return []
    return [
        NotificationTarget(
            target_id=DISCORD_BOT_TARGET_ID,
            label="discord-bot",
            kind="discord_bot",
        )
    ]


def _notification_target_ids(values: list[str]) -> set[str]:
    """
    Normalizes stored notification target IDs.

    Parameters:
    ----------
    values : list[str]
        Target identifiers stored on a live-game notification record.

    Returns:
    -------
    set[str]
        Current target IDs, including compatibility for records saved before
        Discord bot delivery used plain target IDs.
    """
    target_ids = set(values)
    if LEGACY_DISCORD_BOT_TARGET_HASH in target_ids:
        target_ids.add(DISCORD_BOT_TARGET_ID)
    return target_ids


def _riot_id(jogador: Jogador) -> str:
    """
    Formats a tracked player's Riot ID.

    Parameters:
    ----------
    jogador : Jogador
        Tracked player row.

    Returns:
    -------
    str
        Riot ID in gameName#tagLine form.
    """
    return f"{jogador.game_name}#{jogador.tag_line}"


def _game_key(current_game: CurrentGameSnapshot) -> str:
    """
    Builds a stable game key for duplicate notification prevention.

    Parameters:
    ----------
    current_game : CurrentGameSnapshot
        Active-game snapshot returned by Riot API.

    Returns:
    -------
    str
        Game identifier string suitable for database uniqueness.
    """
    if current_game.game_id is not None:
        return str(current_game.game_id)
    return f"{current_game.platform_id or 'unknown'}-{current_game.game_start_timestamp_ms or 'unknown'}"


def _match_id_from_notificacao(notificacao: JogoAoVivoNotificacao, jogador: Jogador) -> str:
    """
    Builds a Match-V5 match ID from a live-game notification record.

    Parameters:
    ----------
    notificacao : JogoAoVivoNotificacao
        Stored live-game detection record.
    jogador : Jogador
        Tracked player that owns the notification record.

    Returns:
    -------
    str
        Match identifier such as BR1_1234567890.
    """
    if "_" in notificacao.game_id:
        return notificacao.game_id
    platform_id = notificacao.platform_id or jogador.platform_route
    return f"{platform_id.upper()}_{notificacao.game_id}"


def _loss_mock_checked_recently(notificacao: JogoAoVivoNotificacao) -> bool:
    """
    Checks whether a pending result lookup is still in its retry cooldown.

    Parameters:
    ----------
    notificacao : JogoAoVivoNotificacao
        Stored live-game detection record.

    Returns:
    -------
    bool
        True when the result was checked recently enough to skip this cycle.
    """
    checked_at = notificacao.loss_mock_checked_at
    if checked_at is None:
        return False
    if checked_at.tzinfo is None:
        checked_at = checked_at.replace(tzinfo=UTC)
    return (datetime.now(UTC) - checked_at).total_seconds() < LOSS_MOCK_RECHECK_SECONDS


_LIVE_GAME_MONITOR = LiveGameMonitor()
