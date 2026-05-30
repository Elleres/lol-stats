"""DTOs for player-related API requests and responses."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class JogadorSyncRequest(BaseModel):
    """Input payload for creating or refreshing a tracked player."""

    game_name: str = Field(..., min_length=3, max_length=16, examples=["Faker"])
    tag_line: str = Field(..., min_length=3, max_length=5, examples=["KR1"])
    platform_route: str = Field(default="br1", min_length=2, max_length=8, examples=["br1"])
    mock_on_loss: bool | None = None
    discord_user_ids: list[str] | None = None


class JogadorUpdateRequest(BaseModel):
    """Input payload for updating local tracked-player settings."""

    mock_on_loss: bool | None = None
    discord_user_ids: list[str] | None = None


class JogadorResponse(BaseModel):
    """Response payload describing a tracked player."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    puuid: str
    game_name: str
    tag_line: str
    platform_route: str
    regional_route: str
    summoner_id: str | None = None
    account_id: str | None = None
    profile_icon_id: int | None = None
    summoner_level: int | None = None
    mock_on_loss: bool = False
    discord_user_ids: list[str] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class JogadorResumoResponse(BaseModel):
    """Response payload with aggregate statistics for a tracked player."""

    jogador: JogadorResponse
    total_partidas: int
    vitorias: int
    derrotas: int
    win_rate: float
    media_kills: float
    media_deaths: float
    media_assists: float


class JogoAtualParticipanteResponse(BaseModel):
    """Response payload describing one active-game participant."""

    puuid: str | None = None
    summoner_id: str | None = None
    summoner_name: str | None = None
    riot_id_game_name: str | None = None
    riot_id_tagline: str | None = None
    team_id: int | None = None
    team_position: str | None = None
    individual_position: str | None = None
    lane: str | None = None
    role: str | None = None
    champion_id: int | None = None
    champion_name: str | None = None
    summoner1_id: int | None = None
    summoner2_id: int | None = None
    is_bot: bool | None = None


class JogoAtualResponse(BaseModel):
    """Response payload for checking whether a tracked player is currently in game."""

    jogador: JogadorResponse
    in_game: bool
    game_id: int | None = None
    platform_id: str | None = None
    game_mode: str | None = None
    game_type: str | None = None
    map_id: int | None = None
    queue_id: int | None = None
    game_start_timestamp_ms: int | None = None
    game_length_seconds: int | None = None
    participants: list[JogoAtualParticipanteResponse] = Field(default_factory=list)
