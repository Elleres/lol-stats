"""FastAPI application entry point for the Riot statistics backend."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware

from app.controllers import jogador_controller, monitoramento_controller, partida_controller
from app.database import init_db
from app.services.discord_bot_runner import start_discord_bot, stop_discord_bot
from app.services.monitoramento_service import start_live_game_monitor, stop_live_game_monitor

PROJECT_DIR = Path(__file__).resolve().parents[1]
FRONTEND_DIR = PROJECT_DIR / "frontend"

app = FastAPI(
    title="Riot Stats API",
    description="Local-first Riot API ingestion and statistics service.",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(jogador_controller.router)
app.include_router(partida_controller.router)
app.include_router(monitoramento_controller.router)
app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")


@app.on_event("startup")
def startup() -> None:
    """
    Initializes database tables before the API starts serving requests.

    Parameters:
    ----------
    None

    Returns:
    -------
    None
        The function initializes local persistence as a startup side effect.
    """
    init_db()
    start_discord_bot()
    start_live_game_monitor()


@app.on_event("shutdown")
def shutdown() -> None:
    """
    Stops background workers before the API process exits.

    Parameters:
    ----------
    None

    Returns:
    -------
    None
        The function stops the live-game monitor thread as a shutdown side effect.
    """
    stop_live_game_monitor()
    stop_discord_bot()


@app.get("/health")
def health() -> dict[str, str]:
    """
    Returns a simple health check payload.

    Parameters:
    ----------
    None

    Returns:
    -------
    dict[str, str]
        API health status.
    """
    return {"status": "ok"}


@app.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
def frontend_index() -> FileResponse:
    """
    Serves the decoupled frontend application shell.

    Parameters:
    ----------
    None

    Returns:
    -------
    FileResponse
        The frontend index.html file rendered by the browser.
    """
    return FileResponse(FRONTEND_DIR / "index.html")
