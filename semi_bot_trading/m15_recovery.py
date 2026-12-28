"""Configuration and closed-candle evaluation for the line-free playbook."""

from datetime import timedelta
import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .chart import build_wave_metrics, load_chart_candles, load_chart_structure
from .line_reaction import LineConfig, dt, evaluate_line, exceeds_recovery_max, price_line, recovery_max_only, recovery_measure
from .strategy.helpers import chart_candles_to_slices
from .trading_sessions import selected_session_end
from .zones import latest_atr

PLAYBOOK = "m15_recovery_v1"
M15_DURATION = timedelta(minutes=15)
SIGNAL_TTL = timedelta(minutes=15)
CaseKey = Literal["long_buy", "long_sell", "short_buy", "short_sell"]
CASE_KEYS = ("long_buy", "long_sell", "short_buy", "short_sell")


class RecoveryCase(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool = False
    entry_mode: Literal["auto", "market", "limit"] = "auto"
    config: LineConfig = Field(default_factory=lambda: LineConfig(recovery_mode="session_price"))


class RecoveryProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    duration_minutes: int = Field(default=240, ge=15, le=1440)
    cases: dict[CaseKey, RecoveryCase] = Field(default_factory=lambda: {
        key: RecoveryCase(entry_mode="auto" if key in ("long_buy", "short_sell") else "market")
        for key in CASE_KEYS
    })

    @model_validator(mode="after")
    def validate_cases(self):
        if set(self.cases) != set(CASE_KEYS):
            raise ValueError("Provide all four recovery cases")
        for key, case in self.cases.items():
            if not case.enabled:
                continue
            config = case_config(key, case)
            config.validate_stop_limits()
            if case.entry_mode == "auto" and config.recovery_side == "opposite":
                raise ValueError(f"{key}: choose Market or Limit")
            if case.entry_mode == "limit" and config.limit_offset <= 0:
                raise ValueError(f"{key}: Limit requires a positive discount")
        return self

    def has_conflict(self):
        return any(self.cases[f"{side}_buy"].enabled and self.cases[f"{side}_sell"].enabled
                   for side in ("long", "short"))


def case_config(key, case):
    same = key in ("long_buy", "short_sell")
    return case.config.model_copy(update={"recovery_side": "same" if same else "opposite"})


def load_recovery_inputs(conn, symbol, now):
    candles = [
        candle for candle in load_chart_candles(conn, symbol, "M15", 115, end=now.isoformat())
        if dt(candle["time"]) + M15_DURATION <= now
    ]
    if not candles:
        return [], [], None, None
    closed = dt(candles[-1]["time"]) + M15_DURATION
    h1 = [
        candle for candle in load_chart_candles(conn, symbol, "H1", 500, end=closed.isoformat())
        if dt(candle["time"]) + timedelta(hours=1) <= closed
    ]
    return candles, h1, latest_atr(chart_candles_to_slices(candles), 14), latest_atr(chart_candles_to_slices(h1), 14)


def inspect_recovery(conn, symbol, profile, candles, h1, atr, h1_atr, now, armed_at, expires_at):
    if not candles:
        return {"detail": "Chưa có nến M15 đã đóng"}, None
    candle = candles[-1]
    opened = dt(candle["time"])
    closed = opened + M15_DURATION
    body = candle["close"] - candle["open"]
    decision = {
        "signal_close": closed.isoformat(),
        "long_size": candle["close"] - candle["low"],
        "short_size": candle["high"] - candle["close"],
    }
    if opened < dt(armed_at):
        return {**decision, "detail": "Bỏ qua nến mở trước lúc Arm"}, None
    if not closed <= now < min(dt(expires_at), closed + SIGNAL_TTL):
        return {**decision, "detail": "Nến chưa đóng hoặc tín hiệu đã hết hạn"}, None
    if body == 0:
        return {**decision, "detail": "Nến doji"}, None
    recovery = "long" if body > 0 else "short"
    key = next((f"{recovery}_{order}" for order in ("buy", "sell") if profile.cases[f"{recovery}_{order}"].enabled), None)
    if key is None:
        return {**decision, "detail": "Không bật case cho hướng Recovery của nến"}, None
    config = case_config(key, profile.cases[key])
    decision["case_key"] = key
    session_close = selected_session_end(config.trade_sessions, candle["time"])
    if session_close is None or now >= session_close:
        return {**decision, "detail": "Ngoài phiên đã chọn"}, None
    if atr is None or h1_atr is None:
        return {**decision, "detail": "Thiếu ATR từ nến đã đóng"}, None
    up, down, _, threshold, up_passed, down_passed = recovery_measure(candles, config)
    decision.update({
        "threshold": threshold if threshold is not None else config.recovery_ratio,
        "threshold_unit": "price" if threshold is not None else "ratio",
        "recovery_ratio": up.ratio if recovery == "long" else down.ratio,
    })
    if recovery_max_only(threshold, config):
        decision.update(threshold=config.max_recovery_price, max_only=True)
    if up_passed and down_passed:
        return {**decision, "detail": "Bỏ qua nến vì cả hai phía đều đạt ngưỡng"}, None
    if not (up_passed if recovery == "long" else down_passed):
        return {**decision, "detail": "Recovery theo hướng thân nến chưa đạt ngưỡng"}, None
    size = up.size if recovery == "long" else down.size
    if exceeds_recovery_max(size, config):
        return {**decision, "detail": f"Recovery {size:.3f} vượt Max Recovery {config.max_recovery_price:g} giá"}, None
    context = {
        "direction": "long" if key.endswith("_buy") else "short", "price": candle["close"],
        "config": config.model_dump(), "armed_at": armed_at, "expires_at": expires_at,
    }
    signal = evaluate_line(context, candles, atr, h1_atr, now, require_line=False)
    if signal is None:
        return {**decision, "detail": "Thiếu nến để tính SL cấu trúc"}, None
    if config.uses_wave_target:
        signal["wave_metrics"] = build_wave_metrics(
            load_chart_structure(conn, symbol, "H1", h1[0]["time"], signal["signal_close_time"]),
            h1, as_of=signal["signal_close_time"],
        )
    decision["detail"] = "Recovery đủ điều kiện"
    return decision, {
        "case_key": key, "config": config.model_dump(), "signal": signal,
        "entry_mode": profile.cases[key].entry_mode,
        "expires_at": min(dt(expires_at), session_close).isoformat(),
    }


class RecoveryPricingError(ValueError):
    """A stale entry must never be chased on a later quote."""


def limit_deadline(attempt):
    ttl = json.loads(attempt["config_json"])["config"]["limit_ttl_minutes"]
    return min(dt(attempt["expires_at"]), dt(attempt["signal_close"]) + timedelta(minutes=ttl))


def persist_recovery_limit(conn, candidate):
    setup = candidate["metadata"]["recovery_setup"]
    if "locked_limit_entry" not in setup:
        return
    with conn:
        changed = conn.execute(
            """UPDATE m15_recovery_attempts SET config_json=?
               WHERE id=? AND status='executing'
               AND COALESCE(json_extract(config_json,'$.locked_limit_entry'),?)=?""",
            (json.dumps(setup), candidate["id"], setup["locked_limit_entry"], setup["locked_limit_entry"]),
        ).rowcount
        if not changed:
            raise RuntimeError("Recovery attempt changed before pricing")


def price_recovery(candidate_id, setup, quote, *, spread=0, tick_size=0):
    signal = setup["signal"]
    key = setup["case_key"]
    direction = "long" if key.endswith("_buy") else "short"
    context = {
        "id": candidate_id, "price": signal["reference_price"], "direction": direction,
        "config": setup["config"], "expires_at": setup["expires_at"],
    }
    try:
        levels = price_line(
            context, signal, quote, signal.get("wave_metrics"),
            stop_quote_offset=spread if direction == "short" and signal["recovery_side"] == "same" else 0,
            tick_size=tick_size, entry_mode=setup["entry_mode"],
        )
    except ValueError as exc:
        raise RecoveryPricingError(str(exc)) from exc
    locked = setup.get("locked_limit_entry")
    if locked is not None and (levels["metadata"]["order_type"] != "limit" or levels["entry"] != locked):
        raise RecoveryPricingError("Locked Limit entry is no longer valid")
    if levels["metadata"]["order_type"] == "limit":
        setup = {**setup, "locked_limit_entry": levels["entry"], "signal": levels["metadata"]["line_signal"]}
    if levels["metadata"]["order_type"] == "market":
        levels["expires_at"] = min(dt(setup["expires_at"]), dt(signal["signal_close_time"]) + SIGNAL_TTL).isoformat()
    levels["metadata"].update({
        "entry_model": f"m15_recovery_{levels['metadata']['order_type']}",
        "recovery_setup": setup, "recovery_case": key, "recovery_direction": signal["recovery_direction"],
    })
    return levels


def stopped_cases(conn, account, symbol, armed_at):
    """Derive locks from durable orders, independent of UI history limits and Apply."""
    from .live_worker import live_trade_idea_id

    cases = {
        live_trade_idea_id(a["id"], account_label=account): a["case_key"]
        for a in conn.execute(
            """SELECT id,case_key FROM m15_recovery_attempts
               WHERE account_label=? AND symbol=? AND armed_at=?""", (account, symbol, armed_at),
        )
    }
    if not cases:
        return []
    rows = conn.execute(
        """SELECT trade_idea_id FROM trade_orders
           WHERE source='live' AND account_label=? AND symbol=?
             AND trade_idea_id IN (SELECT value FROM json_each(?))
             AND (status='stopped' OR (status='closed' AND COALESCE(
                 json_extract(metadata_json,'$.closed_by_sl'),
                 (side='buy' AND close_price<=stop_loss) OR (side='sell' AND close_price>=stop_loss)
             )))""", (account, symbol, json.dumps(list(cases))),
    )
    return sorted({cases[r["trade_idea_id"]] for r in rows})


def execution_is_current(conn, candidate_id, account_label, symbol, now):
    row = conn.execute(
        """SELECT p.updated_at,a.status,a.expires_at,a.signal_close,a.armed_at,a.case_key,p.armed_at AS profile_armed_at
        FROM m15_recovery_attempts a JOIN m15_recovery_profiles p
          ON p.account_label=a.account_label AND p.symbol=a.symbol
        JOIN account_execution_controls ctl ON ctl.account_label=a.account_label
        WHERE a.id=? AND a.account_label=? AND a.symbol=? AND ctl.worker_status!='retired'""",
        (candidate_id, account_label, symbol),
    ).fetchone()
    return bool(row and row["status"] == "executing" and row["armed_at"] == row["profile_armed_at"]
                and dt(row["signal_close"]) > dt(row["updated_at"])
                and dt(row["signal_close"]) - M15_DURATION >= dt(row["armed_at"])
                and dt(row["signal_close"]) <= now
                and row["case_key"] not in stopped_cases(conn, account_label, symbol, row["armed_at"])
                and now < min(dt(row["expires_at"]), dt(row["signal_close"]) + SIGNAL_TTL))
