"""Read-only, single-feed research snapshots. No execution or account data."""
import argparse
import hashlib
import json
import sqlite3
import tomllib
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from ..chart import CHART_INDICATOR_WARMUP_CANDLES
from ..context import recent_atr
from ..line_reaction_market_snapshot import RUNNER_CANDLE_LIMITS, ema_snapshot
from ..structure import CandleView, detect_swing_structure
from ..volume_profile import (
    MIN_PREVIOUS_BROKER_DAY_M1_BARS, VOLUME_PROFILE_SESSION_LOOKBACK_BARS,
    VolumeProfileError, calculate_fixed_range_profile, instrument_tick_size,
)

ROOT = Path(__file__).resolve().parents[2]
HOUR = timedelta(hours=1)
STEP = {"M1": HOUR / 60, "M15": HOUR / 4, "H1": HOUR, "H4": 4 * HOUR, "D1": 24 * HOUR}
LIMITS = {**RUNNER_CANDLE_LIMITS, "H4": 120, "D1": 60}
FIELDS = "open_time,close_time,open,high,low,close,volume"
NY = ZoneInfo("America/New_York")
parse = datetime.fromisoformat


def trading_time(t):
    """Approximate gold schedule, excluding the NY rollover and weekend."""
    local = t.astimezone(NY)
    day, hour = local.weekday(), local.hour
    return not (day == 5 or day == 6 and hour < 18 or day == 4 and hour >= 17 or hour == 17)


def has_trading_time(start, stop):
    """NY market hours change on hour boundaries, even across DST weekends."""
    while start < stop:
        if trading_time(start):
            return True
        start = start.replace(minute=0, second=0, microsecond=0) + HOUR
    return False


def trading_expiry(cutoff, bars=16):
    if not isinstance(bars, int) or not 1 <= bars <= 96:
        raise ValueError("invalid M15 horizon")
    while bars:
        if trading_time(cutoff):
            bars -= 1
        cutoff += STEP["M15"]
    return cutoff


def read_bars(db, symbol, source, tf, cutoff, limit):
    query = f"""SELECT {FIELDS} FROM candles WHERE symbol=? AND source=?
        AND timeframe=? AND close_time<=?"""
    params = (symbol, source, tf, cutoff.isoformat())
    # Main table is unique by symbol/timeframe/open_time, regardless of feed.
    if tf in ("H4", "D1") and db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='analyst_candle_overlaps'"
    ).fetchone():
        query += f""" UNION ALL SELECT {FIELDS} FROM analyst_candle_overlaps x
            WHERE symbol=? AND source=? AND timeframe=? AND close_time<=?
            AND NOT EXISTS (SELECT 1 FROM candles c WHERE c.symbol=x.symbol
                AND c.timeframe=x.timeframe AND c.open_time=x.open_time AND c.source=x.source)"""
        params += params
    rows = db.execute(query + " ORDER BY open_time DESC LIMIT ?", (*params, limit)).fetchall()
    bars = []
    for row in reversed(rows):
        bar = dict(row)
        start, end = parse(bar["open_time"]), parse(bar["close_time"])
        if end > cutoff or end - start != STEP[tf] or start.utcoffset() != timedelta(0):
            raise ValueError(f"Invalid {tf} timestamp: {start}")
        if bars and parse(bars[-1]["close_time"]) > start:
            raise ValueError(f"Overlapping {tf} at {start}")
        if not (0 < bar["low"] <= min(bar["open"], bar["close"])
                <= max(bar["open"], bar["close"]) <= bar["high"]):
            raise ValueError(f"Invalid {tf} OHLC at {start}")
        bars.append(bar)
    return bars


def aggregate_h4(hourly, anchor_hour):
    """Only complete four-hour windows aligned to the broker's UTC day."""
    result = []
    for i, bar in enumerate(hourly):
        start = parse(bar["open_time"])
        if (start.hour - anchor_hour) % 4:
            continue
        group = hourly[i:i+4]
        if len(group) != 4 or parse(group[-1]["close_time"]) != start + 4 * HOUR:
            continue
        result.append(dict(open_time=bar["open_time"], close_time=group[-1]["close_time"],
                           open=bar["open"], close=group[-1]["close"],
                           high=max(b["high"] for b in group), low=min(b["low"] for b in group),
                           volume=sum(b["volume"] for b in group) if all(
                               b["volume"] is not None for b in group) else None))
    return result


def structure(bars, symbol, tf, window, tolerance):
    views = [CandleView(b["open_time"], b["high"], b["low"], b["close"]) for b in bars]
    closes = {b["open_time"]: b["close_time"] for b in bars}
    swings, zigzag = [], []
    for p in detect_swing_structure(views, symbol, tf, window, tolerance):
        side = p.metadata["swing_type"]
        swing = dict(time=p.event_time, side=side, price=p.price, label=p.metadata["structure_label"],
                     confirmed_at=closes[p.metadata["confirmed_at"]])
        swings.append(swing)
        if not zigzag or zigzag[-1]["side"] != side:
            zigzag.append(swing)
        elif (p.price > zigzag[-1]["price"] if side == "high" else p.price < zigzag[-1]["price"]):
            zigzag[-1] = swing
    return {"swings": swings, "zigzag": zigzag}


def frame(bars, symbol, tf, config):
    visible = bars[-LIMITS[tf]:]
    ema = ema_snapshot(bars, len(visible))
    for i, point in enumerate(ema["samples"], len(bars) - len(ema["samples"]) + 1):
        for period in (34, 200):
            if i < period:
                point[f"ema_{period}"] = None
    gaps = [(a["close_time"], b["open_time"]) for a, b in zip(visible, visible[1:])
            if a["close_time"] != b["open_time"]]
    window = config["timeframes"].get(tf, config["timeframes"]["H1"])["window"]
    return dict(candles=visible, count=len(visible), gaps=gaps,
                trading_dates=len({b["open_time"][:10] for b in visible}),
                last_close=visible[-1]["close_time"] if visible else None,
                ema=ema, atr14=recent_atr(bars, 14) if len(bars) >= 15 else None,
                **structure(visible, symbol, tf, window, config["tolerance"]))


def profiles(minutes, symbol, cutoff, tick):
    # Only a scheduled break separates sessions. A long in-session outage
    # must not silently reset the profile to the bars after the outage.
    out = {name: {"status": "unavailable", "reason": "no_m1_session_boundary"}
           for name in ("previous_broker_day", "current_broker_day")}
    sessions = {}
    for bar in minutes:
        day = (parse(bar["open_time"]).astimezone(NY) - 18 * HOUR).date()
        sessions.setdefault(day, []).append(bar)
    current_day = (cutoff.astimezone(NY) - 18 * HOUR - STEP["M1"]).date()
    previous_day = current_day - timedelta(days=1)
    while previous_day.weekday() in (4, 5):
        previous_day -= timedelta(days=1)
    with closing(sqlite3.connect(":memory:")) as tmp:
        tmp.row_factory = sqlite3.Row
        tmp.execute(f"CREATE TABLE candles(symbol,timeframe,{FIELDS})")
        tmp.execute("CREATE TABLE instrument_metadata(symbol,trade_tick_size,point)")
        tmp.execute("INSERT INTO instrument_metadata VALUES(?,?,?)", (symbol, tick, tick))
        tmp.executemany("INSERT INTO candles VALUES(?,?,?,?,?,?,?,?,?)",
                        [(symbol, "M1", *(b[k] for k in FIELDS.split(","))) for b in minutes])
        for name, day in (("current_broker_day", current_day), ("previous_broker_day", previous_day)):
            rows = sessions.get(day)
            if not rows:
                continue
            start, last = parse(rows[0]["open_time"]), parse(rows[-1]["close_time"])
            current = name == "current_broker_day"
            opening = datetime.combine(day, datetime.min.time(), NY).replace(hour=18).astimezone(UTC)
            delay = (start - opening) / STEP["M1"]
            if (last - start != STEP["M1"] * len(rows) or (current and last != cutoff)
                    or not 0 <= delay <= 5
                    or (not current and last < opening + 23 * HOUR - 5 * STEP["M1"])
                    or (not current and len(rows) < MIN_PREVIOUS_BROKER_DAY_M1_BARS)):
                out[name] = {"status": "unavailable", "reason": "incomplete_m1"}
                continue
            try:
                profile = calculate_fixed_range_profile(tmp, symbol=symbol, start=start, end=last,
                                                        closed_as_of=cutoff)
                out[name] = dict(profile, status="ready", last_bar_close=last.isoformat(),
                                 opening_delay_minutes=delay)
            except VolumeProfileError as exc:
                out[name] = {"status": "unavailable", "reason": str(exc)}
    return out


def extrema(bars):
    if not bars:
        return None
    return dict(high=max(b["high"] for b in bars), low=min(b["low"] for b in bars),
                start=bars[0]["open_time"], end=bars[-1]["close_time"], count=len(bars))


def references(daily, intraday, cutoff):
    monday = cutoff.replace(hour=0, minute=0) - timedelta(days=cutoff.weekday())
    last_week = [b for b in daily if monday - timedelta(days=7) <= parse(b["open_time"]) < monday]
    # Require all weekdays rather than silently accepting a partial week.
    days = {parse(b["open_time"]).weekday() for b in last_week}
    # XAUUSDm/c native D1 opens at UTC midnight, including Sunday stubs.
    end = cutoff.replace(hour=0, minute=0, second=0, microsecond=0)
    while not has_trading_time(end - STEP["D1"], end):
        end -= STEP["D1"]
    sunday = None
    if (end - STEP["D1"]).weekday() == 6:
        sunday = extrema([b for b in daily if parse(b["close_time"]) == end])
        end -= 2 * STEP["D1"]
    levels = {"previous_week": extrema(last_week) if set(range(5)) <= days else None,
              "previous_day": extrema([b for b in daily if parse(b["close_time"]) == end])}
    if sunday:
        levels["sunday"] = sunday
    for name, zone, hour in (("asia", "Asia/Tokyo", 9), ("london", "Europe/London", 8),
                             ("new_york", "America/New_York", 8)):
        start = datetime.combine(cutoff.date(), datetime.min.time(), ZoneInfo(zone)).replace(
            hour=hour).astimezone(UTC)
        end = min(start + 8 * HOUR, cutoff)
        bars = [b for b in intraday if start <= parse(b["open_time"]) < end]
        levels[name] = extrema(bars) if len(bars) * STEP["M15"] == end - start else None
    return levels


def build_snapshot(db, cutoff, *, source, symbol="XAUUSD", environment="DEV"):
    if cutoff.tzinfo is None:
        raise ValueError("Use a timezone-aware M15 close")
    cutoff = cutoff.astimezone(UTC)
    if cutoff.minute % 15 or cutoff.second or cutoff.microsecond:
        raise ValueError("Use a timezone-aware M15 close")
    db.row_factory = sqlite3.Row
    with (ROOT / "config/trading.toml").open("rb") as f:
        config = tomllib.load(f)["structure"]["swing"]
    tick, tick_source = instrument_tick_size(db, symbol)
    bars = {tf: read_bars(db, symbol, source, tf, cutoff, limit + CHART_INDICATOR_WARMUP_CANDLES)
            for tf, limit in LIMITS.items()}
    minutes = read_bars(db, symbol, source, "M1", cutoff, VOLUME_PROFILE_SESSION_LOOKBACK_BARS)
    # Never bridge a missing trading interval when constructing higher-frame legs.
    # Only explicit broker closures can excuse an otherwise tradable gap.
    overrides = []
    if source == "mt5:XAUUSDm":
        calendar_path = ROOT / "config/market-analyst.toml"
        if calendar_path.is_file():
            cal = tomllib.loads(calendar_path.read_text(encoding="utf8"))
            overrides = [(parse(a),parse(b)) for a,b in cal.get("verified_breaks_utc",[])]
            if any(not a.tzinfo or not b.tzinfo or a>=b for a,b in overrides):
                raise ValueError("Invalid verified broker closure")
    def unexpected(a,b):
        left,right = parse(a),parse(b)
        for start,stop in sorted(overrides):
            if stop <= left or start >= right:
                continue
            if start > left and has_trading_time(left,start):
                return True
            left = max(left,stop)
        return left < right and has_trading_time(left,right)
    interruptions = {}
    scheduled = {}
    for tf in ("H4","D1"):
        rows = bars[tf]
        pauses = [(a["close_time"], b["open_time"]) for a,b in zip(rows,rows[1:])
                  if a["close_time"]!=b["open_time"]]
        gaps = [(a,b) for a,b in pauses if unexpected(a,b)]
        scheduled[tf] = [g for g in pauses if g not in gaps]
        if gaps:
            interruptions[tf] = gaps
            bars[tf] = [b for b in rows if b["open_time"] >= gaps[-1][1]]
    frames = {tf: frame(data, symbol, tf, config) for tf, data in bars.items()}
    vp = profiles(minutes, symbol, cutoff, tick)
    levels = references(bars["D1"], frames["M15"]["candles"], cutoff)
    closed = not trading_time(cutoff - STEP["M1"])
    blockers, missing = [], ["macro"]
    for tf, data in bars.items():
        if tf in interruptions:
            frames[tf]["unexpected_gaps"] = interruptions[tf]
            missing.append(tf+".gaps")
            if len(data)<15 and tf not in missing:
                missing.append(tf)
        if not data or cutoff - parse(data[-1]["close_time"]) >= STEP[tf]:
            if tf not in missing:
                (blockers if tf in ("H1", "M15") else missing).append(tf)
        if tf in ("H1", "M15") and len(data) < 15:
            blockers.append(f"{tf}.insufficient_history")
        if tf in ("H1", "M15"):
            gaps = [(a, b) for a, b in frames[tf]["gaps"] if unexpected(a,b)]
            frames[tf]["unexpected_gaps"] = gaps
            if gaps:
                missing.append(f"{tf}.gaps")
                if len(data) < 15 or gaps[-1][1] > data[-15]["open_time"]:
                    blockers.append(f"{tf}.recent_gap")
        if len(data) < 200:
            missing.append(f"{tf}.ema200")
    if source=="mt5:XAUUSDm":
        for tf,f in frames.items():
            f["scheduled_breaks"] = scheduled.get(tf,[g for g in f["gaps"] if not unexpected(*g)])
    if closed:
        blockers.append("market_closed")
    if "fallback" in tick_source:
        missing.append("tick_size")
    missing.extend(k for k, v in vp.items() if v["status"] != "ready")
    missing.extend(k for k in ("previous_day", "previous_week") if not levels[k])
    # Never treat an unverified reconstruction as a native H4 observation.
    anchors = {parse(b["open_time"]).hour for b in bars["D1"]}
    preview = aggregate_h4(bars["H1"], anchors.pop()) if len(anchors) == 1 else []
    native = {b["open_time"]: b for b in bars["H4"]}
    overlap = [b for b in preview if b["open_time"] in native]
    mismatches = [b["open_time"] for b in overlap if any(
        b[k] != native[b["open_time"]][k] for k in ("open", "high", "low", "close"))]
    if mismatches:
        missing.append("H4.mismatch")
        if "H4" not in missing:
            missing.append("H4")
    payload = dict(symbol=symbol, source=source, environment=environment, as_of_utc=cutoff.isoformat(),
                   timezone="UTC", tick_size=tick, tick_source=tick_source, frames=frames,
                   levels=levels, tick_volume_profiles=vp, m1_count=len(minutes),
                   h4_audit=dict(compared=len(overlap), mismatches=mismatches,
                                 preview_only=preview[-LIMITS["H4"]:] if not native else []),
                   data_status="blocked" if blockers else "degraded" if missing else "ready",
                   blockers=blockers, missing=missing)
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True, allow_nan=False).encode()).hexdigest()
    return dict(**payload, data_hash=digest, generated_at_utc=datetime.now(UTC).isoformat())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--as-of", type=parse, required=True)
    parser.add_argument("--source", required=True)
    parser.add_argument("--db", type=Path, default=ROOT / "var/trading.sqlite3")
    args = parser.parse_args()
    with closing(sqlite3.connect(args.db.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        result = build_snapshot(db, args.as_of, source=args.source)
    out = ROOT / "var/market-analyst-snapshots"
    out.mkdir(parents=True, exist_ok=True)
    path = out / (result["data_hash"] + ".json")
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf8")
    print(path, result["data_status"], result["blockers"], result["missing"])


if __name__ == "__main__":
    main()
