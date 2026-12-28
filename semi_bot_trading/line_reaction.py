"""Human-authored Line Reaction plans and a pure closed-candle evaluator."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR
from typing import Literal
import math
from pydantic import BaseModel, Field, ConfigDict, field_validator, model_validator

from .strategy.helpers import close_extreme_recovery_metrics
from .strategy.h1_impulse_retest_v1 import apply_h1_impulse_target_mode
from .trading_sessions import SESSION_NAMES, session_name

PLAYBOOK = "line_reaction_v1"
SESSION_ENDED_BEFORE_EXECUTION = "Selected Line trading session ended before broker execution"
AUTO_LIMIT_RECOVERY_THRESHOLD = 3.0
AUTO_LIMIT_BASE_RETRACE = 0.20
AUTO_LIMIT_RETRACE_PER_RATIO = 0.10
AUTO_LIMIT_MAX_RETRACE = 0.45
STOP_LOOKBACK_BARS = 4
DEFAULT_SESSION_RECOVERY_PRICES = {
    "asian": 9.0,
    "london": 8.0,
    "london_ny": 12.0,
    "new_york": 10.0,
}
DEFAULT_LINE_TRADE_SESSIONS = tuple(DEFAULT_SESSION_RECOVERY_PRICES)


class LineConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    recovery_side: Literal["same", "opposite", "both"] = "same"
    reverse_risk_reward: Literal[1.5, 2.0, 2.5, 3.0] = 2.0
    recovery_ratio: float = Field(default=2.0, ge=1, le=10)
    recovery_mode: Literal["average_body", "price", "session_price"] = "average_body"
    recovery_price: float = Field(default=8.0, gt=0)
    max_recovery_price: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    recovery_price_by_session: dict[str, float] = Field(
        default_factory=lambda: dict(DEFAULT_SESSION_RECOVERY_PRICES)
    )
    body_period: int = Field(default=20, ge=5, le=100)
    stop_mode: Literal["prior_m15_extreme", "trigger_wick"] = "prior_m15_extreme"
    stop_buffer_atr: float = Field(default=0.1, ge=0, le=1)
    max_stop_h1_atr: float = Field(default=1.0, ge=0.01, le=1.0)
    min_stop_h1_atr: float = Field(default=0.618, ge=0, le=1.0)
    limit_offset: float = Field(default=0, ge=0, le=50)
    limit_ttl_minutes: int = Field(default=60, ge=5, le=1440)
    risk_reward: Literal[1.5, 2.0, 2.5, 3.0] = 2.0
    target_mode: Literal["fixed_rr", "wave_safe", "wave_base"] = "fixed_rr"
    partial_enabled: bool = False
    partial_trigger_r: float = Field(default=1, ge=0.5, le=1.5)
    partial_fraction: float = Field(default=0, ge=0, le=0.5)
    trade_sessions: list[str] = Field(
        default_factory=lambda: list(DEFAULT_LINE_TRADE_SESSIONS), min_length=1, max_length=5
    )

    @model_validator(mode="before")
    @classmethod
    def normalize_legacy_stop_limits(cls, value):
        if not isinstance(value, dict):
            return value
        config = dict(value)
        legacy_mode = config.pop("execution_mode", None)
        if legacy_mode == "reverse":
            config.setdefault("recovery_side", "opposite")
        config.pop("min_stop_price", None)
        max_stop = config.get("max_stop_h1_atr")
        if isinstance(max_stop, (float, int)) and 1.0 < max_stop <= 1.2:
            config["max_stop_h1_atr"] = 1.0
        return config

    @field_validator("recovery_price_by_session")
    @classmethod
    def valid_session_recovery_prices(cls, value):
        invalid = [name for name in value if name not in DEFAULT_LINE_TRADE_SESSIONS]
        if invalid:
            raise ValueError("Unknown recovery session: " + ", ".join(invalid))
        if any(not math.isfinite(price) or price <= 0 for price in value.values()):
            raise ValueError("Session recovery prices must be finite and greater than zero")
        return value

    @model_validator(mode="after")
    def validate_session_price_profile(self):
        if self.recovery_mode != "session_price":
            return self
        if "off_hours" in self.trade_sessions:
            raise ValueError("Off-hours is disabled for Session Price recovery")
        missing = [name for name in self.trade_sessions if name not in self.recovery_price_by_session]
        if missing:
            raise ValueError("Missing recovery price for session: " + ", ".join(missing))
        return self

    @field_validator("trade_sessions")
    @classmethod
    def unique_sessions(cls, value):
        unique = list(dict.fromkeys(value))
        invalid = [name for name in unique if name not in SESSION_NAMES]
        if invalid:
            raise ValueError("Unknown trading session: " + ", ".join(invalid))
        return unique

    def validate_stop_limits(self) -> None:
        if self.recovery_side != "opposite" and self.max_stop_h1_atr < self.min_stop_h1_atr:
            raise ValueError("Line Max SL is below Min SL")

    @property
    def uses_wave_target(self) -> bool:
        return self.recovery_side != "opposite" and self.target_mode != "fixed_rr"


class LineCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    symbol: str = Field(default="XAUUSD", min_length=1, max_length=30)
    account_labels: list[str] = Field(default_factory=list, max_length=20)
    # Kept for older API clients; new clients send account_labels.
    account_label: str | None = Field(default=None, min_length=1, max_length=100)
    client_request_id: str | None = Field(default=None, min_length=8, max_length=100)
    direction: Literal["long", "short"]
    price: float = Field(gt=0)
    expires_in_minutes: int | None = Field(default=None, ge=15, le=10080)
    config: LineConfig = Field(default_factory=LineConfig)
    visual_start: str | None = None
    visual_end: str | None = None

    @model_validator(mode="after")
    def validate_visual_span(self):
        self.config.validate_stop_limits()
        labels = self.account_labels or ([self.account_label] if self.account_label else [])
        labels = list(dict.fromkeys(label.strip() for label in labels if label.strip()))
        if not labels:
            raise ValueError("At least one account is required")
        self.account_labels = labels
        if (self.visual_start is None) != (self.visual_end is None):
            raise ValueError("Both visual endpoints are required")
        if self.visual_start is not None:
            span_minutes = (dt(self.visual_end) - dt(self.visual_start)).total_seconds() / 60
            if span_minutes <= 0:
                raise ValueError("Visual end must follow visual start")
            if not 15 <= span_minutes <= 10080:
                raise ValueError("Line duration must be between 15 minutes and 7 days")
        return self


def dt(value):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("Timestamp requires timezone")
    return parsed.astimezone(timezone.utc)


def exceeds_recovery_max(size: float, cfg: LineConfig) -> bool:
    return cfg.max_recovery_price is not None and size > cfg.max_recovery_price + 1e-9


def recovery_max_only(threshold, cfg: LineConfig) -> bool:
    return threshold is not None and cfg.max_recovery_price is not None and cfg.max_recovery_price < threshold


def recovery_measure(candles, cfg):
    up = close_extreme_recovery_metrics(candles, "long", cfg.body_period, cfg.recovery_ratio)
    down = close_extreme_recovery_metrics(candles, "short", cfg.body_period, cfg.recovery_ratio)
    session = session_name(candles[-1]["time"]) if cfg.recovery_mode == "session_price" else None
    threshold = cfg.recovery_price_by_session.get(session) if session else (
        cfg.recovery_price if cfg.recovery_mode == "price" else None
    )
    up_passed, down_passed = (up.passed, down.passed) if threshold is None else (
        up.size >= threshold, down.size >= threshold
    )
    if recovery_max_only(threshold, cfg):
        # Only the candle body determines direction. Check the cap on that side below.
        candle = candles[-1]
        up_passed = candle["close"] > candle["open"]
        down_passed = candle["close"] < candle["open"]
    return up, down, session, threshold, up_passed, down_passed


def evaluate_line(line, candles, atr, h1_atr, now, *, require_line=True):
    cfg = LineConfig.model_validate(line["config"])
    if not candles or not all(math.isfinite(x) and x > 0 for x in (atr, h1_atr)):
        return None
    candle = candles[-1]
    opened = dt(candle["time"])
    closed = opened + timedelta(minutes=15)
    # Allow the candle forming at Arm, but never reuse one already closed at Arm.
    if closed <= dt(line["armed_at"]) or closed > now or now >= dt(line["expires_at"]):
        return None
    # Never execute an old candle after restart or an extended entry gate.
    if now >= closed + timedelta(minutes=15):
        return None
    if require_line and not candle["low"] <= line["price"] <= candle["high"]:
        return None
    body = candle["close"] - candle["open"]
    if body == 0 or (require_line and body * (candle["close"] - line["price"]) <= 0):
        return None
    recovery_direction = "long" if body > 0 else "short"
    recovery_side = "same" if recovery_direction == line["direction"] else "opposite"
    if cfg.recovery_side not in (recovery_side, "both"):
        return None
    opposite = recovery_side == "opposite"
    lookback_bars = STOP_LOOKBACK_BARS if not opposite and cfg.stop_mode == "prior_m15_extreme" else 0
    if len(candles) <= lookback_bars:
        return None
    sign = 1 if recovery_direction == "long" else -1
    up, down, recovery_session, recovery_price_threshold, up_passed, down_passed = recovery_measure(candles, cfg)
    if recovery_session and (recovery_session not in cfg.trade_sessions or recovery_price_threshold is None):
        return None
    if (up_passed and down_passed) or not (up_passed if sign == 1 else down_passed):
        return None
    recovery_size = up.size if sign == 1 else down.size
    if exceeds_recovery_max(recovery_size, cfg):
        return None
    signal = {
        "signal_time": candle["time"], "signal_close_time": closed.isoformat(),
        "reference_price": candle["close"], "atr": atr, "h1_atr": h1_atr,
        "recovery_long": up.ratio, "recovery_short": down.ratio,
        "recovery_long_size": up.size, "recovery_short_size": down.size,
        "recovery_average_body": up.average_body,
        "recovery_mode": cfg.recovery_mode,
        "recovery_side": recovery_side, "recovery_direction": recovery_direction,
        "recovery_session": recovery_session,
        "recovery_price_threshold": cfg.max_recovery_price if recovery_max_only(recovery_price_threshold, cfg) else recovery_price_threshold,
        **({"recovery_max_only": True} if recovery_max_only(recovery_price_threshold, cfg) else {}),
        **({"max_recovery_price": cfg.max_recovery_price} if cfg.max_recovery_price is not None else {}),
    }
    if opposite:
        return {
            **signal,
            "max_distance": h1_atr,
        }
    anchor_candles = candles[-(lookback_bars + 1):]
    # Standalone M15 Recovery keeps its previous four-bar anchor.
    if lookback_bars and not require_line:
        anchor_candles = anchor_candles[:-1]
    if sign == 1:
        anchor = min(anchor_candles, key=lambda item: item["low"])
        anchor_price = anchor["low"]
    else:
        anchor = max(anchor_candles, key=lambda item: item["high"])
        anchor_price = anchor["high"]
    structural = anchor_price - sign * cfg.stop_buffer_atr * atr
    return {
        **signal, "structural_stop": structural,
        "stop_anchor": {"price": anchor_price, "time": anchor["time"], "lookback_bars": lookback_bars},
        "max_distance": cfg.max_stop_h1_atr * h1_atr,
    }


def _entry_discount_plan(cfg: LineConfig, signal: dict, direction: str) -> dict:
    ratio_key = "recovery_long" if direction == "long" else "recovery_short"
    size_key = "recovery_long_size" if direction == "long" else "recovery_short_size"
    ratio = float(signal.get(ratio_key) or 0)
    atr = float(signal.get("atr") or 0)
    recovery_size = signal.get(size_key)
    if recovery_size is None and atr > 0:
        reference = float(signal.get("reference_price") or 0)
        structural = float(signal.get("structural_stop") or 0)
        wick = (
            structural + cfg.stop_buffer_atr * atr
            if direction == "long"
            else structural - cfg.stop_buffer_atr * atr
        )
        recovery_size = reference - wick if direction == "long" else wick - reference
    recovery_size = float(recovery_size or 0)
    values = (ratio, recovery_size)
    if not all(math.isfinite(value) and value >= 0 for value in values):
        ratio = recovery_size = 0

    retracement = 0.0
    auto_offset = 0.0
    if cfg.recovery_mode == "average_body" and ratio >= AUTO_LIMIT_RECOVERY_THRESHOLD and recovery_size > 0:
        retracement = min(
            AUTO_LIMIT_BASE_RETRACE
            + (ratio - AUTO_LIMIT_RECOVERY_THRESHOLD) * AUTO_LIMIT_RETRACE_PER_RATIO,
            AUTO_LIMIT_MAX_RETRACE,
        )
        auto_offset = recovery_size * retracement

    manual_offset = float(cfg.limit_offset)
    effective_offset = max(manual_offset, auto_offset)
    source = (
        "market"
        if effective_offset <= 0
        else "auto_recovery"
        if auto_offset > manual_offset
        else "manual"
    )
    return {
        "source": source,
        "manual_offset": round(manual_offset, 5),
        "auto_offset": round(auto_offset, 5),
        "effective_offset": round(effective_offset, 5),
        "recovery_ratio": round(ratio, 4),
        "recovery_size": round(recovery_size, 5),
        "retracement_fraction": round(retracement, 4),
        "auto_threshold": AUTO_LIMIT_RECOVERY_THRESHOLD,
    }


LINE_MARKET_DISTANCE_EPSILON = 1e-8


def _round_to_tick(price: float, tick_size: float, *, up: bool) -> float:
    if not tick_size:
        return price
    tick = Decimal(str(tick_size))
    ticks = Decimal(str(price)) / tick
    nearest = ticks.to_integral_value()
    if abs(float((ticks - nearest) * tick)) <= LINE_MARKET_DISTANCE_EPSILON:
        return float(nearest * tick)
    return float(ticks.to_integral_value(rounding=ROUND_CEILING if up else ROUND_FLOOR) * tick)


def validate_line_market_stop(quote: float, stop: float, sign: int, max_distance: float, min_distance: float) -> None:
    """Recheck quote drift against the ATR distances used while pricing."""
    if max_distance < min_distance:
        raise ValueError("Line Max SL is below Min SL")
    actual = (quote - stop) * sign
    if (not math.isfinite(actual) or actual <= 0 or actual < min_distance - LINE_MARKET_DISTANCE_EPSILON
            or actual > max_distance + LINE_MARKET_DISTANCE_EPSILON):
        raise ValueError(
            "Line market moved outside validated SL geometry "
            f"(quote={quote:.5f}, stop={stop:.5f}, distance={actual:.10f}, max={max_distance:.10f}, min={min_distance:.10f})"
        )


def price_line(line, signal, broker_price, wave_metrics=None, *, stop_quote_offset=0.0, tick_size=0.0, entry_mode="auto"):
    cfg = LineConfig.model_validate(line["config"])
    h1_atr = signal.get("h1_atr")
    if h1_atr is None or not math.isfinite(h1_atr) or h1_atr <= 0:
        raise ValueError("Line signal is missing a valid H1 ATR")
    recovery_side = signal.get("recovery_side", "same")
    if recovery_side not in ("same", "opposite") or cfg.recovery_side not in (recovery_side, "both"):
        raise ValueError("Line recovery configuration requires a new M15 signal")
    if recovery_side == "opposite":
        expected_direction = "short" if line["direction"] == "long" else "long"
        if signal.get("recovery_direction") != expected_direction:
            raise ValueError("Opposite recovery requires a new M15 signal")
        return _price_opposite_recovery(line, signal, cfg, broker_price, h1_atr, tick_size, entry_mode)
    sign = 1 if line["direction"] == "long" else -1
    structural = signal["structural_stop"]
    cap = cfg.max_stop_h1_atr * h1_atr
    min_distance = cfg.min_stop_h1_atr * h1_atr
    if cap < min_distance:
        raise ValueError("Line Max SL is below Min SL")
    distance = sign * (broker_price - structural)
    if distance <= 0:
        raise ValueError("Broker price has crossed structural invalidation")
    discount = _entry_discount_plan(cfg, signal, line["direction"])
    if entry_mode == "market":
        discount.update(source="market", effective_offset=0)
    if entry_mode == "limit" and discount["effective_offset"] <= 0:
        raise ValueError("Limit requires a positive entry discount")
    cap_limit = signal.get("max_sl_limit")
    if cap_limit is not None:
        kind, entry = "limit", cap_limit
    elif discount["effective_offset"] > 0:
        kind, entry = "limit", signal["reference_price"] - sign * discount["effective_offset"]
    else:
        kind, entry = "market", broker_price
    if kind == "limit":
        entry = _round_to_tick(entry, tick_size, up=sign < 0)
    if kind == "limit" and sign * (broker_price - entry) <= 0:
        if cap_limit is not None:
            raise ValueError("Max SL retracement limit was already reached before sending")
        raise ValueError("Discount limit is no longer on the valid side of broker price")
    if sign * (entry - structural) <= 0:
        raise ValueError("Discount entry crosses the structural stop")
    # Compare the entry quote with the structural stop in the broker's exit quote.
    quoted_structural_stop = _round_to_tick(structural + stop_quote_offset, tick_size, up=sign < 0)
    natural_distance = sign * (entry - quoted_structural_stop)
    needs_retracement = natural_distance > cap + LINE_MARKET_DISTANCE_EPSILON
    if needs_retracement:
        if entry_mode == "market":
            raise ValueError("Market entry exceeds Max SL")
        entry = _round_to_tick(quoted_structural_stop + sign * cap, tick_size, up=sign < 0)
        if sign * (broker_price - entry) <= 0 or sign * (entry - structural) <= 0:
            raise ValueError("Max SL requires an invalid retracement limit")
        kind = "limit"
        natural_distance = sign * (entry - quoted_structural_stop)
    if needs_retracement or cap_limit is not None:
        if cap_limit is None:
            signal = {**signal, "max_sl_limit": entry}
        discount.update(
            source="atr_cap_limit",
            effective_offset=round(sign * (signal["reference_price"] - entry), 5),
        )
    stop = quoted_structural_stop
    if natural_distance < min_distance - LINE_MARKET_DISTANCE_EPSILON:
        stop = _round_to_tick(entry - sign * min_distance, tick_size, up=sign < 0)
    distance = sign * (entry - stop)
    if distance <= 0 or distance > cap + LINE_MARKET_DISTANCE_EPSILON:
        raise ValueError("No valid SL on the broker tick grid within Min and Max SL")
    stop_source = "prior_m15_extreme" if signal.get("stop_anchor", {}).get("lookback_bars", 0) else "reaction_wick"
    reward = distance * cfg.risk_reward
    target_detail = {"mode": "fixed_rr"}
    if cfg.target_mode != "fixed_rr":
        preview = apply_h1_impulse_target_mode(
            {"direction": line["direction"], "entry": entry, "stop_loss": stop,
             "risk_reward": cfg.risk_reward, "parameters": {"wave_safe_fraction": 0.625, "min_wave_samples": 3}},
            wave_metrics or {}, requested_mode=cfg.target_mode,
        )
        # Explicit wave mode must have enough evidence and at least 2R.
        option = next(x for x in preview["target_plan"]["options"] if x["mode"] == cfg.target_mode)
        if not option["available"]:
            raise ValueError(option["reason"])
        wave_reward = abs(float(option["price"]) - entry)
        if wave_reward < 2 * distance:
            raise ValueError("Wave target does not support minimum 2R")
        reward = min(wave_reward, cfg.risk_reward * distance)
        target_detail = option
    target = _round_to_tick(entry + sign * reward, tick_size, up=sign > 0 if cfg.target_mode == "fixed_rr" else sign < 0)
    reward = sign * (target - entry)
    if reward <= 0 or (cfg.target_mode != "fixed_rr" and reward < 2 * distance - LINE_MARKET_DISTANCE_EPSILON):
        raise ValueError("No valid take profit on the broker tick grid")
    expiry = min(dt(line["expires_at"]), dt(signal["signal_close_time"]) + timedelta(minutes=cfg.limit_ttl_minutes))
    return {
        "entry": entry, "stop_loss": stop, "take_profit": [target],
        "risk_reward": reward / distance, "expires_at": expiry.isoformat(),
        "metadata": {
            "order_type": kind, "entry_model": "line_reaction_" + kind,
            "line_id": line["id"], "line_price": line["price"], "line_signal": {**signal, "max_distance": cap},
            "entry_discount": discount,
            "stop_quote_offset": round(stop_quote_offset, 5),
            "stop_source": "minimum_distance" if stop != quoted_structural_stop else stop_source,
            "stop_distance_floor": {"minimum": min_distance,
                "before": natural_distance, "after": distance,
                "added_buffer": distance - natural_distance},
            "target_detail": target_detail, "line_config": cfg.model_dump(),
            "partial_take_profit": {"enabled": cfg.partial_enabled,
                "trigger_r": cfg.partial_trigger_r, "close_fraction": cfg.partial_fraction,
                "move_stop_to": "breakeven", "breakeven_buffer": 0},
        },
    }


def _price_opposite_recovery(line, signal, cfg, quote, h1_atr, tick_size, entry_mode):
    direction = line["direction"]
    sign = 1 if direction == "long" else -1
    order_type = "limit" if entry_mode == "limit" else "market"
    entry = quote
    if order_type == "limit":
        entry = _round_to_tick(signal["reference_price"] - sign * cfg.limit_offset, tick_size, up=sign < 0)
        if cfg.limit_offset <= 0 or sign * (quote - entry) <= 0:
            raise ValueError("Discount Limit is no longer on the valid side of broker price")
    if not math.isfinite(entry) or entry <= 0:
        raise ValueError("Line is missing a valid Market quote")
    # Round toward the entry so the stop stays within the H1 ATR risk cap.
    stop = _round_to_tick(entry - sign * h1_atr, tick_size, up=sign > 0)
    validate_line_market_stop(entry, stop, sign, h1_atr, 0)
    distance = sign * (entry - stop)
    target = _round_to_tick(entry + sign * distance * cfg.reverse_risk_reward, tick_size, up=sign > 0)
    if min(stop, target) <= 0:
        raise ValueError("Line has a non-positive SL or TP")
    ttl = cfg.limit_ttl_minutes if order_type == "limit" else 15
    expiry = min(dt(line["expires_at"]), dt(signal["signal_close_time"]) + timedelta(minutes=ttl))
    return {
        "entry": entry, "stop_loss": stop, "take_profit": [target],
        "risk_reward": sign * (target - entry) / distance, "expires_at": expiry.isoformat(),
        "metadata": {
            "order_type": order_type, "entry_model": f"line_reaction_opposite_recovery_{order_type}",
            "line_id": line["id"], "line_price": line["price"],
            "line_signal": signal, "line_config": cfg.model_dump(),
            "recovery_direction": signal["recovery_direction"], "execution_direction": direction,
            "stop_source": "fixed_h1_atr", "stop_distance_floor": {"minimum": 0},
            "target_detail": {"mode": "fixed_rr"},
            "partial_take_profit": {"enabled": cfg.partial_enabled,
                "trigger_r": cfg.partial_trigger_r, "close_fraction": cfg.partial_fraction,
                "move_stop_to": "breakeven", "breakeven_buffer": 0},
        },
    }
