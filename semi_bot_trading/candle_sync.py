"""Closed XAUUSDm history sync. No account login or execution calls."""
import argparse
import json
import math
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from .candles import Candle
from .timeframes import timeframe_delta

ROOT = Path(__file__).resolve().parents[1]
SYMBOL, BROKER = "XAUUSD", "XAUUSDm"
SOURCE = "mt5:" + BROKER
LIMITS = {"M1": 43200, "M5": 4032, "M15": 1800, "H1": 1300, "H4": 6000, "D1": 1200}
HIGH = ("H4", "D1")


def closed_rates(rates, tf, now):
    delta = timeframe_delta(tf)
    rows = []
    previous = None
    for item in rates:
        start = datetime.fromtimestamp(int(item["time"]), UTC)
        if previous is not None and start <= previous:
            raise ValueError(f"{tf}: duplicate or unordered bars")
        previous = start
        if start + delta > now:
            continue
        values = [float(item[k]) for k in ("open", "high", "low", "close", "tick_volume")]
        o, h, l, c, v = values
        if (not all(map(math.isfinite, values)) or v < 0 or
                not 0 < l <= min(o, c) <= max(o, c) <= h or start.timestamp() % delta.total_seconds()):
            raise ValueError(f"{tf}: invalid candle at {start}")
        rows.append(Candle(SYMBOL, tf, start, start + delta, *values, SOURCE))
    if not rows:
        raise ValueError(f"{tf}: no closed rates")
    return rows


def save(db, tf, bars):
    """Fill missing slots only. Keep other feeds intact on timestamp collisions."""
    stats = dict(received=len(bars), added=0, separate=0, other_feed=0, differences=0,
                 last_open=bars[-1].open_time.isoformat())
    def difference(start, old, new):
        stats["differences"] += 1
        samples = stats.setdefault("samples", [])
        if len(samples) < 10:
            names = ("close_time", "open", "high", "low", "close", "volume")
            samples.append(dict(open_time=start, fields={
                k: {"stored": a, "mt5": b} for k, a, b in zip(names, old, new) if a != b
            }))

    with db:
        db.execute("BEGIN IMMEDIATE")
        existing = {r[0]: r[1:] for r in db.execute(
            """SELECT open_time,source,close_time,open,high,low,close,volume FROM candles
               WHERE symbol=? AND timeframe=? AND open_time BETWEEN ? AND ?""",
            (SYMBOL, tf, bars[0].open_time.isoformat(), stats["last_open"]))}
        inserts, overlaps = [], []
        for b in bars:
            start = b.open_time.isoformat()
            values = (b.close_time.isoformat(), b.open, b.high, b.low, b.close, b.volume)
            old = existing.get(start)
            if old is None:
                inserts.append((b.id, SYMBOL, tf, start, *values, SOURCE))
            elif old[0] != SOURCE:
                stats["other_feed"] += 1
                if tf in HIGH:
                    overlaps.append((SYMBOL, tf, start, SOURCE, *values))
            elif old[1:] != values:
                difference(start, old[1:], values)
        db.executemany("""INSERT INTO candles
            (id,symbol,timeframe,open_time,close_time,open,high,low,close,volume,source)
            VALUES(?,?,?,?,?,?,?,?,?,?,?)""", inserts)
        stats["added"] = len(inserts)
        if overlaps:
            db.execute("""CREATE TABLE IF NOT EXISTS analyst_candle_overlaps(
                symbol TEXT NOT NULL,timeframe TEXT NOT NULL,open_time TEXT NOT NULL,source TEXT NOT NULL,
                close_time TEXT NOT NULL,open REAL NOT NULL,high REAL NOT NULL,low REAL NOT NULL,
                close REAL NOT NULL,volume REAL,PRIMARY KEY(symbol,timeframe,open_time,source))""")
            stats["separate"] = db.executemany("""INSERT INTO analyst_candle_overlaps
                (symbol,timeframe,open_time,source,close_time,open,high,low,close,volume)
                VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING""", overlaps).rowcount
            for row in overlaps:
                old = db.execute("""SELECT close_time,open,high,low,close,volume
                    FROM analyst_candle_overlaps WHERE symbol=? AND timeframe=? AND open_time=? AND source=?""",
                    row[:4]).fetchone()
                if tuple(old) != row[4:]:
                    difference(row[2], old, row[4:])
    stats["status"] = "warning" if stats["differences"] else "success"
    return stats


def sync_frame(db, tf, fetch, now, audit):
    n = count_needed(db, tf, now, audit)

    def read():
        rates = fetch(n)
        if rates is None or len(rates) < n:
            raise RuntimeError(f"Insufficient MT5 history for {n} bars")
        return closed_rates(rates, tf, now)

    result = save(db, tf, read())
    if result["differences"]:
        result["verification"] = "unavailable"
        try:
            refreshed = {bar.open_time.isoformat(): bar for bar in read()}
            for sample in result["samples"]:
                bar = refreshed.get(sample["open_time"])
                if bar:
                    for field, detail in sample["fields"].items():
                        value = getattr(bar, field)
                        detail["recheck"] = value.isoformat() if field == "close_time" else value
            result["verification"] = "sampled"
        except (RuntimeError, ValueError):
            pass  # Keep the original warning even if the second fetch fails.
    return result


def finalize(report):
    warning = any(stat.get("status") == "warning" for label in ("dev", "live")
                  for stat in report.get(label, {}).values())
    report["status"] = "failed" if not report["ok"] else "warning" if warning else "success"
    report["ok"] = report["status"] == "success"
    return {"success": 0, "failed": 1, "warning": 2}[report["status"]]


def count_needed(db, tf, now, audit):
    latest = db.execute("""SELECT max(close_time) FROM candles
        WHERE symbol=? AND timeframe=? AND source=?""", (SYMBOL, tf, SOURCE)).fetchone()[0]
    if audit or not latest:
        return LIMITS[tf]
    elapsed = (now - datetime.fromisoformat(latest)) // timeframe_delta(tf)
    return min(LIMITS[tf], max(12, elapsed + 3))


def run(args, report):
    import MetaTrader5 as mt
    now = datetime.now(UTC)
    report["at"] = now.isoformat()
    if not mt.initialize(str(args.terminal), timeout=15000):
        raise RuntimeError(f"MT5 unavailable: {mt.last_error()}")
    try:
        info = mt.terminal_info()
        if not info or not info.connected or not mt.symbol_info(BROKER):
            raise RuntimeError("Exness terminal disconnected or XAUUSDm unavailable")
        targets = {"dev": (ROOT / "var/trading.sqlite3", LIMITS)}
        if args.live_db:
            targets["live"] = (args.live_db, HIGH)
        for label, (path, frames) in targets.items():
            report[label] = {}
            with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True, timeout=10)) as db:
                for tf in frames:
                    try:
                        period = getattr(mt, "TIMEFRAME_" + tf)
                        report[label][tf] = sync_frame(
                            db, tf, lambda n: mt.copy_rates_from_pos(BROKER, period, 0, n), now, args.audit)
                    except (ValueError, RuntimeError, sqlite3.Error) as exc:
                        report[label][tf] = {"status": "failed", "error": str(exc)}
                        report["ok"] = False
    finally:
        mt.shutdown()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--terminal", type=Path, required=True)
    parser.add_argument("--live-db", type=Path, help="Optional LIVE database, H4/D1 only")
    parser.add_argument("--audit", action="store_true", help="Scan the entire configured history window")
    args = parser.parse_args()
    target = ROOT / "var/candle-sync-status.json"
    today = datetime.now(UTC).date().isoformat()
    try:
        last_audit = json.loads(target.read_text(encoding="utf8")).get("last_audit")
    except (OSError, ValueError):
        last_audit = None
    args.audit = args.audit or last_audit != today
    report = {"ok": True, "audit": args.audit, "last_audit": last_audit}
    try:
        run(args, report)
    except Exception as exc:
        report.update(ok=False, error=str(exc))
    if args.audit and report["ok"]:
        report["last_audit"] = today
    code = finalize(report)
    if code:
        warning = target.with_name("candle-sync-last-issue.json")
        warning.write_text(json.dumps(report, indent=2), encoding="utf8")
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps(report, indent=2), encoding="utf8")
    tmp.replace(target)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
