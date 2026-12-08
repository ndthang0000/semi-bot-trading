"""Shared request and response types for the Line Reaction agent API."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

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



class LineReview(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    id: str
    direction: Literal["long", "short"]
    price: float
    status: str
    action: Literal["keep", "extend", "move", "cancel", "wait_confirmation"]
    evidence: str
    proposed_price: float | None
    proposed_expires_at_utc: str | None


class SessionRecovery(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    asian: float
    london: float
    london_ny: float
    new_york: float


class LineProposalConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    recovery_mode: Literal["session_price", "price", "average_body"]
    recovery_price: float | None
    recovery_price_by_session: SessionRecovery | None
    recovery_ratio: float | None
    body_period: int | None
    stop_buffer_atr: float
    max_stop_h1_atr: float
    min_stop_h1_atr: float
    limit_offset: float
    limit_ttl_minutes: int
    risk_reward: float
    target_mode: Literal["fixed_rr", "wave_safe", "wave_base"]
    trade_sessions: list[Literal["asian", "london", "london_ny", "new_york", "off_hours"]]

    @model_validator(mode="before")
    @classmethod
    def normalize_legacy_stop_floor(cls, value):
        if isinstance(value, dict) and "min_stop_price" in value:
            return {"min_stop_h1_atr": LineConfig().min_stop_h1_atr, **LineConfig.normalize_legacy_stop_limits(value)}
        return value


class LineProposal(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    direction: Literal["long", "short"]
    price: float
    zone: str
    evidence: str
    invalidation: str
    expires_in_minutes: int
    config: LineProposalConfig


class ZoneReview(BaseModel):
    model_config = ConfigDict(extra="forbid")

    disposition: Literal["propose", "watch", "keep_existing", "reject"]
    zone: str
    evidence: str
    follow_up: str


class LineOperatorDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    skill_version: str
    candle_close_utc: str
    decision: Literal["SKIP", "NO_ACTION", "PROPOSE_LINES"]
    reason: str
    existing_lines: list[LineReview]
    proposals: list[LineProposal]
    zone_review: list[ZoneReview]

    @property
    def has_line_adjustments(self) -> bool:
        return any(line.action in {"move", "extend", "cancel"} for line in self.existing_lines)
