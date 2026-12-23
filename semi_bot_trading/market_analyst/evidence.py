"""Point-in-time observations used by the offline market analyst."""
import hashlib
import json
from dataclasses import asdict
from decimal import Decimal, ROUND_HALF_UP
from statistics import median

from ..context import score_bias_from_structure
from ..price_action import atr_before_candle, candle_metrics, detect_displacement_candle
from ..smc_zones import detect_fvg_zones
from ..structure import CandleView, SwingLevel, detect_break_structure
from ..zones import CandleSlice, SwingPoint, detect_support_resistance_zones


def quantize(price, tick):
    step = Decimal(str(tick))
    return float((Decimal(str(price)) / step).to_integral_value(rounding=ROUND_HALF_UP) * step)


def fmt(price):
    return f"{price:.10f}".rstrip("0").rstrip(".")


def stable_id(prefix, data):
    raw = json.dumps(data, sort_keys=True, allow_nan=False).encode()
    return prefix + hashlib.sha256(raw).hexdigest()[:16]


def evidence(kind, tf, low, high, times, confirmed, group, reason, role=None, **details):
    record = dict(version=1, kind=kind, timeframe=tf, low=low, high=high,
                  formed_at=details.get("pivot_time", times[-1]), confirmed_at=confirmed, candle_times=times,
                  group=group, role=role, reason=reason, details=details)
    return dict(id=stable_id("E", record), **record)


def h1_context(snapshot, cfg, app):
    data = snapshot["frames"]["H1"]
    bars, swings = data["candles"], data["swings"]
    symbol = snapshot["symbol"]
    candles = [CandleSlice(b["open_time"], b["high"], b["low"], b["close"], b["open"]) for b in bars]
    views = [CandleView(c.open_time, c.high, c.low, c.close) for c in candles]
    points = [SwingPoint(s["time"], s["label"], s["price"], s["time"], s["side"]) for s in swings]
    levels = [SwingLevel(p.id, p.point_type, p.swing_type, p.price, p.event_time, s["confirmed_at"])
              for p, s in zip(points, swings)]
    breaks = detect_break_structure(views, levels, symbol, "H1", app.breaks.close_break_buffer)
    bias = score_bias_from_structure(
        [asdict(p) for p in points[-app.bias.recent_swings:]],
        [asdict(b) for b in breaks[-app.bias.recent_breaks:]], bars)
    sr = app.support_resistance
    zones = detect_support_resistance_zones(
        points, symbol, "H1", sr.tolerance_pct, sr.min_zone_width, sr.min_touches,
        sr.max_zones, candles, sr.atr_width_multiplier)
    smc = app.smc_zones
    zones += detect_fvg_zones(
        candles, symbol, "H1", max_zones=smc.max_fvg_zones,
        middle_candle_atr_multiplier=smc.fvg_middle_candle_atr_multiplier,
        gap_atr_ratio=smc.fvg_gap_atr_ratio, min_width_atr_ratio=smc.fvg_min_width_atr_ratio,
        max_width_atr_ratio=smc.fvg_max_width_atr_ratio,
        third_candle_follow_through_required=smc.fvg_third_candle_follow_through_required,
        third_candle_min_body_ratio=smc.fvg_third_candle_min_body_ratio,
        max_active_days=smc.fvg_h1_max_active_days, decay_start_days=smc.fvg_h1_decay_start_days)
    times = [c.open_time for c in candles]
    confirmations = {s["time"]: s["confirmed_at"] for s in swings}
    observations = []
    for z in zones:
        if z.status != "active":
            continue
        if z.zone_type == "fvg":
            index = times.index(z.detected_at)
            inputs = times[index-2:index+1]
            confirmed = bars[index]["close_time"]
            group = "move:" + inputs[1]
        else:
            inputs = sorted(z.metadata["swing_point_times"])
            confirmed = max(confirmations[t] for t in inputs)
            group = "sr"
        role = "support" if z.direction == "bullish" else "resistance"
        if any((b["close"] < z.price_low if role == "support" else b["close"] > z.price_high)
               for b in bars if b["close_time"] > confirmed):
            continue
        name = {"support": "Hỗ trợ", "resistance": "Kháng cự", "fvg": "FVG"}[z.zone_type]
        lo, hi = (quantize(v, snapshot["tick_size"]) for v in (z.price_low, z.price_high))
        observations.append(evidence(z.zone_type, "H1", lo, hi, inputs,
                                     confirmed, group, f"{name} H1 {fmt(lo)}–{fmt(hi)}",
                                     role, detector=z.detector))
    pa = app.price_action
    atr = atr_before_candle(candles, pa.atr_period)
    n = cfg["impulse_history"]
    bodies = [abs(c.close - c.open) for c in candles]
    for i in range(n, len(candles)):
        c = candles[i]
        typical = median(bodies[i-n:i])
        metrics = candle_metrics(c)
        if not typical or bodies[i] < typical * cfg["impulse_body_multiple"] or not metrics:
            continue
        if not detect_displacement_candle(c, metrics, atr[i], symbol, "H1",
                                          pa.displacement_atr_multiplier, pa.displacement_body_ratio):
            continue
        reason = (f"Impulse H1 mở {fmt(c.open)}, đóng {fmt(c.close)}, "
                  f"thân {bodies[i]:.3f} gấp {bodies[i]/typical:.2f} lần trung vị {n} nến trước")
        observations.append(evidence("impulse", "H1", c.open, c.open, [c.open_time], bars[i]["close_time"],
                                     "move:" + c.open_time, reason,
                                     "support" if c.close > c.open else "resistance",
                                     median_body=typical, lookback_start=times[i-n]))
    return bias, observations


def reference_evidence(snapshot):
    labels = {"sunday":"phiên Chủ Nhật", "previous_week": "tuần trước", "previous_day": "ngày trước",
              "asia": "phiên Á", "london": "phiên London", "new_york": "phiên New York"}
    for name, ref in snapshot["levels"].items():
        if not ref:
            continue
        tf = "D1" if name.startswith("previous") or name=="sunday" else "M15"
        bars = [b for b in snapshot["frames"][tf]["candles"]
                if ref["start"] <= b["open_time"] < ref["end"]]
        for field in ("high", "low"):
            price = ref[field]
            times = [b["open_time"] for b in bars if b[field] == price]
            if times:
                yield evidence(name, tf, price, price, times, ref["end"], "reference:" + times[-1],
                               f"{'Đỉnh' if field == 'high' else 'Đáy'} {labels[name]} {fmt(price)}", field=field)
