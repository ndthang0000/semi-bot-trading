"""Chronological, offline execution of Line Reaction plans on closed candles."""

from bisect import bisect_right
from collections import Counter, deque
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
import math
from random import Random
from typing import Annotated
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field

from .backtest import BacktestResult, BacktestTrade, load_backtest_candles_between, load_backtest_candles_before
from .line_reaction import PLAYBOOK, LineConfig, dt, evaluate_line, price_line, validate_line_market_stop
from .live_worker import _is_weekday_daily_window, _is_weekend_risk_window
from .risk_manager import lot_size_within_budget
from .strategy.helpers import chart_candles_to_slices
from .structure import CandleView, detect_swing_structure
from .trading_sessions import selected_session_end
from .volume_profile import instrument_tick_size
from .zones import latest_atr


SIGNAL_AGE = timedelta(minutes=15)
OVERNIGHT_FLATTEN = (16, 50)
OVERNIGHT_RESUME = (18, 5)
ONE_MINUTE = timedelta(minutes=1)
MIN_TIMESTAMP = datetime.min.replace(tzinfo=UTC).isoformat()


class SwingLineSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)

    price_offset: float = 5.0
    require_stronger_same_side: bool = True
    expiry_hours: float = Field(default=72.0, gt=0)
    breakout_atr: float = Field(default=1.0, ge=0)
    breakout_closes: int = Field(default=2, ge=0)
    overlap_atr: float = Field(default=0.35, ge=0)


class FibonacciLineSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)

    min_wave_size: float = Field(default=120.0, gt=0)
    levels: tuple[Annotated[float, Field(gt=0, lt=1)], ...] = Field(default=(0.5, 0.618), min_length=1)


@dataclass(frozen=True)
class SimulationOptions:
    spread: float
    slippage: float = 0.0
    seed: int = 0
    spread_account: str | None = None
    execution_timeframe: str = "M1"
    ohlc_basis: str = "bid"
    max_spread: float = 2.0
    initial_balance: float = 10000.0
    risk_pct: float = 1.0
    daily_loss_pct: float = 5.0
    contract_size: float = 100.0
    volume_min: float = 0.01
    volume_step: float = 0.01
    volume_max: float = 100.0
    max_trades_per_day: int = 4
    price_tick_size: float | None = None

    def __post_init__(self):
        costs = (self.spread, self.slippage, self.max_spread)
        positive = (self.initial_balance, self.risk_pct, self.daily_loss_pct, self.contract_size,
                    self.volume_min, self.volume_step, self.volume_max)
        if any(not math.isfinite(n) or n < 0 for n in costs):
            raise ValueError("Spread, slippage and max spread must be finite and non-negative")
        if any(not math.isfinite(n) or n <= 0 for n in positive) or self.volume_min > self.volume_max:
            raise ValueError("Invalid simulated account or contract parameters")
        if self.execution_timeframe not in {"M1", "M15"} or self.ohlc_basis not in {"bid", "mid"}:
            raise ValueError("Unsupported price inputs")
        if self.price_tick_size is not None and (not math.isfinite(self.price_tick_size) or self.price_tick_size <= 0):
            raise ValueError("Invalid simulated price tick size")


@dataclass
class SimulatedOrder:
    line: dict
    signal: dict
    levels: dict
    sent_at: datetime
    expires_at: datetime
    quantity: float
    entry: float | None = None
    opened_at: datetime | None = None
    entry_phase: str | None = None


def swing_lines(h1, symbol, window, tolerance, config, settings: SwingLineSettings = SwingLineSettings()):
    """Build candidates in pivot order, using each right-hand candle's close as confirmation."""
    views = [CandleView(bar["open_time"], bar["high"], bar["low"], bar["close"]) for bar in h1]
    closes = {bar["open_time"]: bar["close_time"] for bar in h1}
    lines = []
    extreme = None
    line_config = config.model_dump()
    # The detector emits pivots in ascending confirmation order for a fixed window.
    for point in detect_swing_structure(views, symbol, "H1", window, tolerance):
        armed_at = closes[point.metadata["confirmed_at"]]
        side = point.metadata["swing_type"]
        high = side == "high"
        line = {
            "id": point.id, "direction": "short" if high else "long",
            "price": point.price - settings.price_offset if high else point.price + settings.price_offset,
            "armed_at": armed_at,
            "expires_at": (dt(armed_at) + timedelta(hours=settings.expiry_hours)).isoformat(),
            "pivot_at": point.event_time, "pivot_price": point.price, "config": line_config,
        }
        if settings.require_stronger_same_side and extreme is not None and side == extreme.metadata["swing_type"]:
            stronger = point.price > extreme.price if high else point.price < extreme.price
            if not stronger:
                line["same_side_extreme"] = {"id": extreme.id, "price": extreme.price}
                lines.append(line)
                continue
        extreme = point
        lines.append(line)
    return sorted(lines, key=lambda line: (line["armed_at"], line["id"]))


def fibonacci_lines(pivots: list[dict], settings: FibonacciLineSettings) -> list[dict]:
    """Emit retracement levels when each new ZigZag extreme becomes known."""
    lines = []
    start = end = None
    for pivot in pivots:
        if pivot.get("same_side_extreme") is not None:
            continue
        if end is None or pivot["direction"] != end["direction"]:
            start = end
        end = pivot
        if start is None or start["pivot_at"] >= end["pivot_at"]:
            continue
        move = end["pivot_price"] - start["pivot_price"]
        if abs(move) <= settings.min_wave_size:
            continue
        # An up leg must end at a high and a down leg at a low.
        if (move > 0) != (end["direction"] == "short"):
            continue
        wave_id = f"{start['id']}:{end['id']}"
        for ratio in dict.fromkeys(settings.levels):
            lines.append({
                **end,
                "id": f"{wave_id}:fib:{ratio}",
                "direction": "long" if move > 0 else "short",
                "price": end["pivot_price"] - move * ratio,
                "fibonacci": {
                    "ratio": ratio,
                    "wave_id": wave_id,
                    "size": abs(move),
                    "start_swing_id": start["id"],
                    "start_price": start["pivot_price"],
                    "end_swing_id": end["id"],
                    "end_price": end["pivot_price"],
                },
            })
    return lines


class LineSimulation:
    def __init__(self, options, observations, swing_settings: SwingLineSettings = SwingLineSettings()):
        self.options = options
        self.swing_settings = swing_settings
        self.h1_closes: deque[tuple[datetime, float]] = deque(maxlen=swing_settings.breakout_closes)
        self.observations = observations
        self.observed_at = [sample[0] for sample in observations]
        self.rng = Random(options.seed)
        self.ny = ZoneInfo("America/New_York")
        self.armed = {}
        self.drafts = {}
        self.signal = None
        self.order = None
        self.trades = []
        self.events = []
        self.counts = Counter()
        self.realized = Counter()
        self.fills_by_day = Counter()
        self.balance = options.initial_balance

    def event(self, action, at, line, **details):
        self.counts[action] += 1
        self.events.append({"event": action, "at": at.isoformat(), "line_id": line["id"],
                            "direction": line["direction"], "line_price": line["price"], **details})

    def working_lines(self):
        yield from self.armed.values()
        if self.signal is not None:
            yield self.signal[0]
        if self.order is not None and self.order.entry is None:
            yield self.order.line

    def arm(self, at, line, h1_atr=None):
        if (extreme := line.get("same_side_extreme")) is not None:
            self.event("line_swing_skipped", at, line, pivot_price=line["pivot_price"],
                       reference_swing_id=extreme["id"], reference_swing_price=extreme["price"])
            return
        radius = self.swing_settings.overlap_atr * (h1_atr or 0)
        if radius > 0:
            for existing in self.working_lines():
                if existing["direction"] != line["direction"]:
                    continue
                wave = line.get("fibonacci")
                if wave and wave["wave_id"] == (existing.get("fibonacci") or {}).get("wave_id"):
                    continue
                distance = abs(existing["price"] - line["price"])
                if distance <= radius:
                    self.event("line_overlap_skipped", at, line, kept_line_id=existing["id"],
                               pivot_price=line["pivot_price"], price_distance=distance, overlap_radius=radius)
                    return
        self.armed[line["id"]] = line
        self.event("armed", at, line, pivot_at=line["pivot_at"], pivot_price=line["pivot_price"],
                   expires_at=line["expires_at"],
                   **({"reason": line["reason"]} if "reason" in line else {}),
                   **({"fibonacci": line["fibonacci"]} if "fibonacci" in line else {}))

    def invalidate_breakouts(self, at, close, h1_atr):
        if self.h1_closes and at - self.h1_closes[-1][0] != timedelta(hours=1):
            self.h1_closes.clear()
        self.h1_closes.append((at, close))
        close_count = self.swing_settings.breakout_closes
        margin = self.swing_settings.breakout_atr * (h1_atr or 0)

        for line in tuple(self.working_lines()):
            armed_at = dt(line["armed_at"])
            if at <= armed_at:
                continue
            sign = 1 if line["direction"] == "long" else -1
            wave = line.get("fibonacci")
            reference = wave["start_price"] if wave else line["pivot_price"]
            penetration = sign * (reference - close)
            if margin > 0 and penetration >= margin:
                reason = "atr_distance"
            elif close_count > 0 and len(self.h1_closes) == close_count and all(
                stamp > armed_at and sign * (reference - price) > 0
                for stamp, price in self.h1_closes
            ):
                reason = "consecutive_h1_closes"
            else:
                continue
            previous_state = "armed"
            if self.signal is not None and self.signal[0]["id"] == line["id"]:
                self.signal = None
                previous_state = "executing"
            elif self.order is not None and self.order.entry is None and self.order.line["id"] == line["id"]:
                self.order = None
                previous_state = "pending"
            else:
                self.armed.pop(line["id"])
            self.event("line_invalidated_breakout", at, line, previous_state=previous_state,
                       reason=reason, pivot_price=line["pivot_price"], h1_close=close, h1_atr=h1_atr,
                       penetration=penetration, breakout_margin=margin if margin > 0 else None,
                       consecutive_closes=close_count if reason == "consecutive_h1_closes" else None,
                       **({"breakout_reference_price": reference} if wave else {}))

    def refresh_lines(self, now):
        if self.order is not None and self.order.entry is None and now >= self.order.expires_at:
            self.event("pending_expired", self.order.expires_at, self.order.line)
            self.order = None
        for line in tuple(self.armed.values()):
            expires = dt(line["expires_at"])
            if now >= expires:
                self.armed.pop(line["id"])
                self.event("line_expired", expires, line)
        if self.signal is None:
            return
        line, signal = self.signal
        deadline = min(dt(line["expires_at"]), dt(signal["signal_close_time"]) + SIGNAL_AGE)
        if now >= deadline:
            self.signal = None
            self.event("signal_expired", deadline, line)
        elif selected_session_end(line["config"]["trade_sessions"], now.isoformat()) is None:
            self.signal = None
            self.armed[line["id"]] = line
            self.armed = dict(sorted(self.armed.items(), key=lambda item: (item[1]["armed_at"], item[0])))
            self.event("signal_reset_session", now, line)

    def apply_manual_action(self, now, action, config):
        if action["kind"] in {"drawing_save", "drawing_delete"}:
            return
        line_id = action["line_id"]
        kind = action["kind"]
        reason = action.get("reason", "")
        if kind == "draft":
            if not dt(action["visual_start"]) <= now < dt(action["visual_end"]):
                raise ValueError("The first endpoint must be visible and the second must be after the Replay cursor")
            line = {
                "id": line_id, "direction": action["direction"], "price": action["price"],
                "visual_start": action["visual_start"], "visual_end": action["visual_end"],
                "expires_at": action["visual_end"], "config": config, "manual": True,
            }
            self.drafts[line_id] = line
            self.event("manual_draft", now, line, **self.manual_line_details(line), reason=reason)
            return
        draft = self.drafts.get(line_id)
        if kind == "arm":
            if draft is None or dt(draft["expires_at"]) <= now:
                raise ValueError("Only a Draft with a future expiry can be armed")
            LineConfig.model_validate(draft["config"]).validate_stop_limits()
            self.drafts.pop(line_id)
            draft.update(armed_at=now.isoformat(), pivot_at=draft["visual_start"], pivot_price=draft["price"], reason=reason)
            self.arm(now, draft)
            return
        if kind == "save":
            line = draft or self.armed.get(line_id)
            if line is None or dt(action["visual_end"]) <= now:
                raise ValueError("Only a Draft or Armed Line can be saved with a future expiry")
            if "visual_start" not in line:
                line["visual_start"] = line["pivot_at"]
            line.update(price=action["price"], visual_end=action["visual_end"], expires_at=action["visual_end"],
                        config=LineConfig.model_validate(action["config"]).model_dump())
            if draft is None:
                line.update(armed_at=now.isoformat(), pivot_price=line["price"])
            self.event("manual_save", now, line, **self.manual_line_details(line), reason=reason)
            return
        if kind == "add":
            self.arm(now, {
                "id": line_id, "direction": action["direction"], "price": action["price"],
                "armed_at": now.isoformat(), "pivot_at": now.isoformat(), "pivot_price": action["price"],
                "expires_at": (now + timedelta(hours=action["hours"])).isoformat(),
                "config": config, "reason": reason, "manual": True,
            })
            return
        line = self.armed.get(line_id)
        if kind == "cancel":
            if draft is not None:
                self.drafts.pop(line_id)
                self.event("manual_cancelled", now, draft, reason=reason)
                return
            if line is None and self.signal is not None and self.signal[0]["id"] == line_id:
                line = self.signal[0]
                self.signal = None
            if line is None and self.order is not None and self.order.entry is None and self.order.line["id"] == line_id:
                line = self.order.line
                self.order = None
            if line is None:
                raise ValueError("Only a working Line can be cancelled")
            self.armed.pop(line_id, None)
            self.event("manual_cancelled", now, line, reason=reason)
            return
        if line is None:
            raise ValueError("Only an Armed Line can be moved or extended")
        if kind == "move":
            line["price"] = action["price"]
            line["pivot_price"] = action["price"]
        elif kind == "extend":
            line["expires_at"] = (dt(line["expires_at"]) + timedelta(hours=action["hours"])).isoformat()
        self.event(f"manual_{kind}", now, line, expires_at=line["expires_at"], reason=reason)

    @staticmethod
    def manual_line_details(line):
        return {key: line[key] for key in ("visual_start", "visual_end", "expires_at", "config")}

    def on_signal_close(self, now, candles, atr, h1_atr):
        self.refresh_lines(now)
        if self.order is not None or self.signal is not None or atr is None or h1_atr is None:
            return
        # evaluate_line uses candle open time, unlike the generic backtest loader.
        window = [{**bar, "time": bar["open_time"]} for bar in candles]
        for line in self.armed.values():
            if selected_session_end(line["config"]["trade_sessions"], now.isoformat()) is None:
                continue
            signal = evaluate_line(line, window, atr, h1_atr, now)
            if signal is not None:
                self.armed.pop(line["id"])
                self.signal = line, signal
                self.event("triggered", now, line, signal=signal)
                return

    def spread_at(self, now):
        index = bisect_right(self.observed_at, now) - 1
        if index >= 0 and now - self.observed_at[index] <= timedelta(seconds=60):
            self.counts["observed_spread_bars"] += 1
            return self.observations[index][1]
        key = "fallback_spread_bars" if self.options.spread_account else "fixed_spread_bars"
        self.counts[key] += 1
        return self.options.spread

    def price_shift(self, spread, *, ask):
        if self.options.ohlc_basis == "bid":
            return spread if ask else 0
        return spread / 2 if ask else -spread / 2

    def adverse_slippage(self):
        return self.rng.uniform(0, self.options.slippage) if self.options.slippage else 0.0

    def send(self, now, raw_open, spread):
        if self.signal is None:
            return
        line, signal = self.signal
        session_end = selected_session_end(line["config"]["trade_sessions"], now.isoformat())
        if session_end is None:
            return
        sign = 1 if line["direction"] == "long" else -1
        quote = raw_open + self.price_shift(spread, ask=sign > 0)
        try:
            levels = price_line(
                line, signal, quote, stop_quote_offset=self.price_shift(spread, ask=sign < 0),
                tick_size=self.options.price_tick_size or 0.0,
            )
        except ValueError:
            self.counts["entry_gate_geometry_attempts"] += 1
            return
        signal = levels["metadata"]["line_signal"]
        self.signal = line, signal
        local = now.astimezone(self.ny)
        if _is_weekend_risk_window(local, (12, 0)) or _is_weekday_daily_window(local, (16, 45), (18, 5)):
            self.counts["entry_gate_rollover_attempts"] += 1
            return
        if self.fills_by_day[now.date()] >= self.options.max_trades_per_day:
            self.counts["entry_gate_daily_trade_count_attempts"] += 1
            return
        if self.options.max_spread and spread > self.options.max_spread:
            self.counts["entry_gate_spread_attempts"] += 1
            return
        distance = abs(levels["entry"] - levels["stop_loss"])
        budget = self.balance * self.options.daily_loss_pct / 100 + min(0.0, self.realized[now.date()])
        if budget <= 0:
            self.counts["entry_gate_daily_loss_attempts"] += 1
            return
        risk = min(self.balance * self.options.risk_pct / 100, budget)
        quantity = lot_size_within_budget(
            risk / (distance * self.options.contract_size),
            volume_min=self.options.volume_min, volume_step=self.options.volume_step, volume_max=self.options.volume_max,
        )
        if quantity == 0:
            self.counts["entry_gate_min_lot_attempts"] += 1
            return
        kind = levels["metadata"]["order_type"]
        expiry = min(dt(levels["expires_at"]), session_end)
        self.signal = None
        if kind == "limit" and now >= expiry:
            self.event("send_expired", now, line, phase="open")
            return
        if kind == "market":
            try:
                pricing = levels["metadata"]
                validate_line_market_stop(quote, levels["stop_loss"], sign, pricing["line_signal"]["max_distance"],
                                          pricing["stop_distance_floor"]["minimum"])
            except ValueError as exc:
                self.event("send_rejected", now, line, reason=str(exc), phase="open")
                return
        self.order = SimulatedOrder(line, signal, levels, now, expiry, quantity)
        self.event("sent", now, line, order_type=kind, planned_entry=levels["entry"],
                   sl=levels["stop_loss"], tp=levels["take_profit"][0], spread=spread, quantity=quantity,
                   expires_at=expiry.isoformat(), phase="open")
        if kind == "market":
            self.fill(now, quote + sign * self.adverse_slippage(), phase="open")

    def fill(self, now, quote, *, phase):
        order = self.order
        order.entry = quote
        order.opened_at = now
        order.entry_phase = phase
        self.fills_by_day[now.date()] += 1
        self.event("filled", now, order.line, entry=quote, phase=phase)

    def finish(self, now, status, raw_exit, *, slip=False, phase="close"):
        order = self.order
        line, levels = order.line, order.levels
        sign = 1 if line["direction"] == "long" else -1
        exit_price = raw_exit - sign * self.adverse_slippage() if slip else raw_exit
        move = (exit_price - order.entry) * sign
        risk = abs(order.entry - levels["stop_loss"]) or abs(levels["entry"] - levels["stop_loss"])
        pnl = move * order.quantity * self.options.contract_size
        pnl_r = move / risk
        self.balance += pnl
        self.realized[now.date()] += pnl
        self.trades.append(BacktestTrade(
            playbook=PLAYBOOK, direction=line["direction"], status=status,
            signal_time=order.signal["signal_close_time"], entry_time=order.opened_at.isoformat(),
            exit_time=now.isoformat(), entry_price=order.entry, stop_loss=levels["stop_loss"],
            take_profit=levels["take_profit"][0], exit_price=exit_price, pnl_r=pnl_r, setup_id=line["id"],
            score=1, risk_reward=levels["risk_reward"], primary_zone_id=None, related_zone_ids=[],
            trigger_point_ids=[line["id"]],
            reason=["M15 recovery at a manually drawn Line" if line.get("manual") else "M15 recovery at a confirmed H1 swing Line"],
            metadata={**levels["metadata"], "pivot_at": line["pivot_at"], "pnl": pnl,
                      "quantity": order.quantity, "armed_at": line["armed_at"],
                      "entry_phase": order.entry_phase, "exit_phase": phase,
                      **({"fibonacci": line["fibonacci"]} if "fibonacci" in line else {})},
        ))
        self.event("closed", now, line, reason=status, exit_price=exit_price, pnl=pnl, pnl_r=pnl_r, phase=phase)
        self.order = None

    def on_execution_bar(self, bar, now, close, *, early_flatten=False):
        self.refresh_lines(now)
        spread = self.spread_at(now)
        if self.order is None:
            self.send(now, bar["open"], spread)
        order = self.order
        if order is None:
            return

        long = order.line["direction"] == "long"
        local = now.astimezone(self.ny)
        exit_shift = self.price_shift(spread, ask=not long)
        exit_open = bar["open"] + exit_shift
        overnight = early_flatten or _is_weekday_daily_window(local, OVERNIGHT_FLATTEN, OVERNIGHT_RESUME)
        weekend = _is_weekend_risk_window(local, (15, 30))
        if overnight or weekend:
            reason = "weekend_flatten" if weekend else "overnight_flatten"
            if order.entry is None:
                self.event("pending_cancelled", now, order.line, reason=reason, phase="open")
                self.order = None
            else:
                self.finish(now, reason, exit_open, slip=True, phase="open")
            return

        intrabar_fill = False
        if order.entry is None:
            quote_shift = self.price_shift(spread, ask=long)
            limit = order.levels["entry"]
            quote_open = bar["open"] + quote_shift
            through_open = quote_open <= limit if long else quote_open >= limit
            quote_edge = bar["low" if long else "high"] + quote_shift
            touched = quote_edge <= limit if long else quote_edge >= limit
            if through_open:
                self.fill(now, quote_open, phase="open")
            elif touched and close <= order.expires_at:
                self.fill(close, limit, phase="close")
                intrabar_fill = True
            else:
                return

        stop = order.levels["stop_loss"]
        target = order.levels["take_profit"][0]
        if not intrabar_fill:
            opened_through_stop = exit_open <= stop if long else exit_open >= stop
            opened_through_target = exit_open >= target if long else exit_open <= target
            if opened_through_stop:
                self.finish(now, "stop_loss", exit_open, slip=True, phase="open")
                return
            if opened_through_target:
                self.finish(now, "take_profit", target, phase="open")
                return
        adverse = bar["low" if long else "high"] + exit_shift
        favorable = bar["high" if long else "low"] + exit_shift
        stop_hit = adverse <= stop if long else adverse >= stop
        target_hit = favorable >= target if long else favorable <= target
        if target_hit and (stop_hit or intrabar_fill):
            self.event("ambiguous_bar", close, order.line, intrabar_fill=intrabar_fill)
        if stop_hit:
            self.finish(close, "stop_loss", stop, slip=True)
        elif target_hit and not intrabar_fill:
            self.finish(close, "take_profit", target)


def settle_execution_bar(conn, symbol, sim, bar, opened, closed):
    """Use minute data only when the overnight cutoff falls inside an execution bar."""
    if sim.order is None or closed - opened <= ONE_MINUTE:
        sim.on_execution_bar(bar, opened, closed)
        return

    local = opened.astimezone(sim.ny)
    cutoff = local.replace(hour=OVERNIGHT_FLATTEN[0], minute=OVERNIGHT_FLATTEN[1], second=0, microsecond=0)
    cutoff = cutoff.astimezone(UTC)
    if local.weekday() >= 4 or not opened < cutoff < closed:
        sim.on_execution_bar(bar, opened, closed)
        return

    minute_bars = load_backtest_candles_between(
        conn, symbol, "M1", (opened + ONE_MINUTE).isoformat(), (cutoff + ONE_MINUTE).isoformat(),
    )
    expected = int((cutoff - opened) / ONE_MINUTE) + 1
    complete = len(minute_bars) == expected and all(
        dt(minute["open_time"]) == opened + i * ONE_MINUTE
        and dt(minute["close_time"]) == opened + (i + 1) * ONE_MINUTE
        for i, minute in enumerate(minute_bars)
    )
    if complete:
        sim.counts["overnight_m1_boundary_bars"] += 1
        for minute in minute_bars:
            sim.on_execution_bar(minute, dt(minute["open_time"]), dt(minute["close_time"]))
    else:
        sim.counts["overnight_m15_open_fallbacks"] += 1
        sim.on_execution_bar(bar, opened, closed, early_flatten=True)


def _atr(candles):
    window = [{**bar, "time": bar["open_time"]} for bar in candles]
    return latest_atr(chart_candles_to_slices(window), 14)


def run_line_reaction_backtest(
    conn, config, symbol, limit, options, line_config, *, start=None, end=None, line_source="h1-swing",
    swing_settings: SwingLineSettings = SwingLineSettings(),
    fibonacci_settings: FibonacciLineSettings = FibonacciLineSettings(),
    manual_actions=(),
):
    """Return the common report model; no broker calls or database writes."""
    line_config.validate_stop_limits()
    manual = line_source == "manual-replay"
    if line_source not in {"h1-swing", "h1-fibonacci", "manual-replay"}:
        raise ValueError(f"Unsupported Line source: {line_source}")
    if (line_config.target_mode != "fixed_rr" or line_config.partial_enabled):
        raise ValueError("This simulator supports fixed RR with partial/BE off")
    if limit < 1:
        raise ValueError("Line Reaction limit must be positive")
    # Reuse the bounded loader for indicators and execution bars. Select the most
    # recent M15 decisions in the requested interval in SQL to avoid a full scan into memory.
    start_text = start or MIN_TIMESTAMP
    end_text = min(end, datetime.now(UTC).isoformat()) if end else datetime.now(UTC).isoformat()
    first, last = conn.execute(
        """SELECT min(close_time),max(close_time) FROM (
               SELECT close_time FROM candles WHERE symbol=? AND timeframe='M15'
                 AND close_time>? AND close_time<=? ORDER BY close_time DESC LIMIT ?)""",
        (symbol, start_text, end_text, limit),
    ).fetchone()
    if first is None:
        raise ValueError("No M15 candles in the requested interval")
    m15 = load_backtest_candles_between(conn, symbol, "M15", first, last)
    body_period = max([line_config.body_period, *(action.get("config", {}).get("body_period", 0) for action in manual_actions)])
    warmup = load_backtest_candles_before(conn, symbol, "M15", first, body_period + 15)
    h1_warmup = load_backtest_candles_before(conn, symbol, "H1", first, 500)
    h1 = h1_warmup + load_backtest_candles_between(conn, symbol, "H1", first, last)
    execution = (m15 if options.execution_timeframe == "M15" else
                 load_backtest_candles_between(conn, symbol, "M1", m15[0]["open_time"], last))
    active_start = dt(first)
    if not manual and (not execution or dt(execution[-1]["open_time"]) < active_start):
        raise ValueError(f"No usable {options.execution_timeframe} execution candles in the requested interval")
    swing = config.swing_for("H1")
    pivot_settings = (
        swing_settings.model_copy(update={"require_stronger_same_side": True})
        if line_source == "h1-fibonacci" else swing_settings
    )
    generated = [] if manual else swing_lines(h1, symbol, swing.window, swing.tolerance, line_config, pivot_settings)
    if line_source == "h1-fibonacci":
        generated = fibonacci_lines(generated, fibonacci_settings)
    plans = [line for line in generated if dt(line["armed_at"]) >= active_start]
    observations = []
    if options.spread_account:
        observations = [(dt(row[0]), float(row[1])) for row in conn.execute(
            """SELECT snapshot_at,spread FROM spread_snapshots
               WHERE symbol=? AND account_label=? AND snapshot_at>=? AND snapshot_at<=?
               ORDER BY snapshot_at,id""",
            (symbol, options.spread_account, (active_start - timedelta(minutes=1)).isoformat(), last),
        ) if math.isfinite(row[1]) and row[1] >= 0]
    if options.price_tick_size is None and conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='instrument_metadata'"
    ).fetchone():
        options = replace(options, price_tick_size=instrument_tick_size(conn, symbol)[0])
    sim = LineSimulation(options, observations, swing_settings)
    h1_times = [dt(bar["close_time"]) for bar in h1]
    h1_closes = {stamp: i for i, stamp in enumerate(h1_times) if stamp >= active_start}
    m15_history = warmup + m15
    m15_closes = {dt(bar["close_time"]): i for i, bar in enumerate(m15, start=len(warmup))}
    actions_by_close = {}
    for action in manual_actions:
        action_time = dt(action["at"])
        if action_time not in m15_closes:
            raise ValueError("Manual action does not match a visible M15 close")
        actions_by_close.setdefault(action_time, []).append(action)
    manual_config = line_config.model_dump()
    execution_index = plan_index = settled_bars = 0
    initial_h1_count = bisect_right(h1_times, active_start)
    h1_atr = _atr(h1[max(0, initial_h1_count - 16):initial_h1_count])
    for cutoff in sorted(h1_closes.keys() | m15_closes.keys()):
        # Settle execution bars first. H1 invalidation then takes priority over
        # arming and evaluating signals at the same close, even across M15 gaps.
        while execution_index < len(execution):
            bar = execution[execution_index]
            closed = dt(bar["close_time"])
            if closed > cutoff:
                break
            execution_index += 1
            opened = dt(bar["open_time"])
            if opened >= active_start:
                settle_execution_bar(conn, symbol, sim, bar, opened, closed)
                settled_bars += 1
        sim.refresh_lines(cutoff)
        if (h1_index := h1_closes.get(cutoff)) is not None:
            h1_atr = _atr(h1[max(0, h1_index - 15):h1_index + 1])
            sim.invalidate_breakouts(cutoff, h1[h1_index]["close"], h1_atr)
        while plan_index < len(plans) and dt(plans[plan_index]["armed_at"]) <= cutoff:
            sim.arm(cutoff, plans[plan_index], h1_atr)
            plan_index += 1
        if (i := m15_closes.get(cutoff)) is not None:
            recent = m15_history[max(0, i - body_period - 14):i + 1]
            sim.on_signal_close(cutoff, recent, _atr(recent), h1_atr)
        for action in actions_by_close.get(cutoff, ()):
            sim.apply_manual_action(cutoff, action, manual_config)

    peak = total_r = drawdown = 0.0
    for trade in sim.trades:
        total_r += trade.pnl_r
        peak = max(peak, total_r)
        drawdown = max(drawdown, peak - total_r)
    diagnostics = {
        "start_utc": first, "end_utc": last, "line_source": line_source, "swing_window": swing.window,
        "swing_offset": swing_settings.price_offset, "line_lifetime_hours": swing_settings.expiry_hours,
        "require_stronger_same_side": pivot_settings.require_stronger_same_side,
        **({"fibonacci": fibonacci_settings.model_dump(mode="json")} if line_source == "h1-fibonacci" else {}),
        "breakout_atr": swing_settings.breakout_atr, "breakout_closes": swing_settings.breakout_closes,
        "overlap_atr": swing_settings.overlap_atr,
        "line_config": line_config.model_dump(), "execution_timeframe": options.execution_timeframe,
        "ohlc_basis": options.ohlc_basis, "spread_account": options.spread_account, "slippage_seed": options.seed,
        "baseline_spread": options.spread, "max_adverse_slippage": options.slippage,
        "price_tick_size": options.price_tick_size,
        "max_spread": options.max_spread, "simulated_start_balance": options.initial_balance,
        "simulated_end_balance": round(sim.balance, 2), "simulated_risk_pct": options.risk_pct,
        "simulated_daily_loss_pct": options.daily_loss_pct, "max_trades_per_day": options.max_trades_per_day,
        "contract_size": options.contract_size,
        "volume_step": options.volume_step, "volume_min": options.volume_min, "volume_max": options.volume_max,
        "counts": dict(sim.counts), "execution_bars": settled_bars,
        "expected_execution_bars_in_m15_coverage": (len(m15) - 1) * (15 if options.execution_timeframe == "M1" else 1),
        "armed_at_end": len(sim.armed), "signal_at_end": sim.signal is not None,
        "pending_at_end": sim.order is not None and sim.order.entry is None,
        "open_at_end": sim.order is not None and sim.order.entry is not None,
        "max_closed_drawdown_r": round(drawdown, 3),
        "limitations": "OHLC execution, flat start, no historical commission/swap/news, latency, margin or broker rejects. "
                       "M1 gaps are not filled from M15; spread is held within each execution bar. "
                       "At the overnight boundary, M15 uses M1 when complete or approximates at the M15 open. "
                       "Simulated USD account. Open positions are not closed at the end of the sample.",
    }
    return BacktestResult(
        trades=sim.trades, timeline_count=len(m15), evaluated_candles=len(m15),
        lookahead_guard=("Manual decisions are applied after their M15 close; triggers use later candles."
                         if manual else "H1 pivot arms only after its last right-hand candle closes; M15 close must be later than arm."),
        spread=options.spread, slippage=options.slippage, auto_accept=True, max_hold_candles=0,
        warmup_candles=len(warmup), symbol=symbol, strategy_timeframe="M15", context_timeframe="H1",
        engine="line-reaction", diagnostics=diagnostics,
    ), sorted(sim.events, key=lambda event: event["at"])
