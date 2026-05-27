"""DTOs for player-related API requests and responses."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class JogadorSyncRequest(BaseModel):
    """Input payload for creating or refreshing a tracked player."""

    game_name: str = Field(..., min_length=3, max_length=16, examples=["Faker"])
    tag_line: str = Field(..., min_length=3, max_length=5, examples=["KR1"])
    platform_route: str = Field(default="br1", min_length=2, max_length=8, examples=["br1"])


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
