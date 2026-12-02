"""Shared request and response types for the Line Reaction agent API."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .line_reaction import LineConfig


class SnapshotFreshness(BaseModel):
    status: Literal["fresh", "stale", "missing", "invalid", "future"]
    age_seconds: float | None = None
    max_age_seconds: int


class LineReactionFreshness(BaseModel):
    closed_m15: SnapshotFreshness
    quote: SnapshotFreshness
    heartbeat: SnapshotFreshness


class LineReactionContext(BaseModel):
    as_of_utc: str
    symbol: str
    playbook: Literal["line_reaction_v1"] = "line_reaction_v1"
    account_label: str
    closed_m15: dict | None
    signal_session: str | None
    atr_14: dict[str, dict]
    quote_snapshot: dict | None
    account_snapshot: dict | None
    worker_snapshot: dict | None
    freshness: LineReactionFreshness
    analysis_ready: bool
    analysis_blockers: list[str] = Field(default_factory=list)
    lines: list[dict]
    lines_truncated: bool
    management: list[dict] | None = None
    candles: dict[str, list[dict]] | None = None
    ema: dict[str, dict] | None = None
    swing_zigzag: dict[str, dict] | None = None
    volume_profile: dict[str, dict] | None = None
    recent_line_history: list[dict] | None = None


class ClosedCandleResponse(BaseModel):
    symbol: str
    timeframe: Literal["M15", "H1"]
    as_of_utc: str
    candles: list[dict]


class LineDetails(BaseModel):
    id: str
    client_group_id: str | None
    direction: Literal["long", "short"]
    price: float
    status: str
    armed_at: str | None
    expires_at: str
    updated_at: str
    config: LineConfig
    signal: dict | None
    last_error: str | None
    visual_start: str | None = None
    visual_end: str | None = None


class LineDraftRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    direction: Literal["long", "short"]
    price: float = Field(gt=0)
    expires_in_minutes: int = Field(ge=15, le=10080)
    request_id: str = Field(min_length=8, max_length=96, pattern=r"^[A-Za-z0-9_.:-]+$")
    config: LineConfig | None = None


class DemoLineArmRequest(LineDraftRequest):
    candle_close_utc: str
