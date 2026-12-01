"""Point-in-time market features for the Codex runner."""

from datetime import datetime, timedelta

from .chart import CHART_INDICATOR_WARMUP_CANDLES, load_chart_structure
from .volume_profile import (
    VOLUME_PROFILE_SESSION_LOOKBACK_BARS,
    VolumeProfileError,
    broker_day_session_opens,
    calculate_fixed_range_profile,
    previous_broker_day_range,
)

RUNNER_CANDLE_LIMITS = {"H1": 300, "M15": 600}


def ema_snapshot(candles: list[dict], visible_count: int) -> dict:
    if not candles:
        return {"warmup_bar_count": 0, "samples": []}
    ema_34 = ema_200 = candles[0]["close"]
    samples = []
    start = max(len(candles) - min(visible_count, 12), 0)
    for index, candle in enumerate(candles):
        close = candle["close"]
        ema_34 += (close - ema_34) * (2 / 35)
        ema_200 += (close - ema_200) * (2 / 201)
        if index >= start:
            samples.append({"close_time": candle["close_time"], "ema_34": round(ema_34, 6),
                            "ema_200": round(ema_200, 6)})
    return {"warmup_bar_count": len(candles) - visible_count, "samples": samples}


def zigzag_snapshot(conn, symbol: str, timeframe: str, candles: list[dict], cutoff: str) -> dict:
    if not candles:
        return {"swings": [], "zigzag": []}
    possible = load_chart_structure(conn, symbol, timeframe, candles[0]["open_time"], candles[-1]["open_time"])
    closes = {bar["open_time"]: bar["close_time"] for bar in candles}
    swings = []
    zigzag = []
    for point in possible:
        metadata = point["metadata"]
        side = metadata.get("swing_type")
        confirmation_close = closes.get(metadata.get("confirmed_at"))
        # Stored confirmed_at is the confirming bar's open, while the pivot
        # depends on that bar's complete high/low.
        if (point["status"] != "confirmed" or side not in {"high", "low"} or not confirmation_close
                or confirmation_close > cutoff):
            continue
        swing = {
            "time": point["time"], "price": point["price"], "side": side,
            "label": metadata.get("structure_label") or point["type"],
            "confirmed_at": confirmation_close,
        }
        swings.append(swing)
        if not zigzag or zigzag[-1]["side"] != side:
            zigzag.append(swing)
        elif (side == "high" and swing["price"] > zigzag[-1]["price"]) or (
            side == "low" and swing["price"] < zigzag[-1]["price"]
        ):
            zigzag[-1] = swing
    return {"swings": swings, "zigzag": list({swing["time"]: swing for swing in zigzag}.values())}


def session_profiles(conn, symbol: str, cutoff: str) -> dict:
    rows = list(reversed(conn.execute(
        """SELECT open_time, close_time FROM candles
           WHERE symbol=? AND timeframe='M1' AND close_time<=?
           ORDER BY open_time DESC LIMIT ?""",
        (symbol, cutoff, VOLUME_PROFILE_SESSION_LOOKBACK_BARS),
    ).fetchall()))
    as_of = datetime.fromisoformat(cutoff)
    opens = broker_day_session_opens(rows)
    if not opens:
        return {
            "previous_broker_day": {"status": "unavailable", "reason": "no_completed_m1_session_boundary"},
            "current_broker_day": {"status": "unavailable", "reason": "no_m1_session_boundary"},
        }
    current_start = opens[-1].replace(minute=0, second=0, microsecond=0)
    previous = previous_broker_day_range(rows, opens)
    profiles = {
        "previous_broker_day": {"status": "unavailable", "reason": "previous_m1_session_too_short"},
        "current_broker_day": {"status": "unavailable", "reason": "m1_data_stale_at_m15_close"},
    }
    ranges = {}
    latest_m1_close = datetime.fromisoformat(rows[-1]["close_time"])
    if as_of - latest_m1_close < timedelta(minutes=15):
        ranges["current_broker_day"] = (current_start, latest_m1_close)
    if previous:
        ranges["previous_broker_day"] = previous[:2]
    for name, (start, end) in ranges.items():
        try:
            profile = calculate_fixed_range_profile(conn, symbol=symbol, start=start, end=end, closed_as_of=as_of)
        except VolumeProfileError as exc:
            profiles[name] = {"status": "unavailable", "reason": str(exc)}
            continue
        profiles[name] = {"status": "ready", **profile}
    return profiles


def market_features(conn, symbol: str, cutoff: str, load_candles) -> tuple[dict, dict, dict]:
    history, ema, structure = {}, {}, {}
    for timeframe, limit in RUNNER_CANDLE_LIMITS.items():
        bars = load_candles(conn, symbol, timeframe, cutoff, limit + CHART_INDICATOR_WARMUP_CANDLES)
        history[timeframe] = bars[-limit:]
        ema[timeframe] = ema_snapshot(bars, len(history[timeframe]))
        structure[timeframe] = zigzag_snapshot(conn, symbol, timeframe, history[timeframe], cutoff)
    return history, ema, structure
