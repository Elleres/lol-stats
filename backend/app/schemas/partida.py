"""DTOs for match-related API requests and responses."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class PartidaSyncRequest(BaseModel):
    """Input payload for collecting recent matches for one Riot ID."""

    game_name: str = Field(..., min_length=3, max_length=16, examples=["Faker"])
    tag_line: str = Field(..., min_length=3, max_length=5, examples=["KR1"])
    platform_route: str = Field(default="br1", min_length=2, max_length=8, examples=["br1"])
    count: int = Field(default=10, ge=1, le=100)


class PartidaResponse(BaseModel):
    """Response payload describing one collected match from the tracked player's view."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    match_id: str
    jogador_id: int
    queue_id: int | None = None
    game_mode: str | None = None
    game_type: str | None = None
    game_creation: datetime | None = None
    game_duration_seconds: int | None = None
    champion_name: str | None = None
    lane: str | None = None
    role: str | None = None
    kills: int | None = None
    deaths: int | None = None
    assists: int | None = None
    win: bool | None = None
    created_at: datetime
    updated_at: datetime
