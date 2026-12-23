"""Read model. Never mix post-publication quotes into frozen model input."""
import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from .snapshot import parse,has_trading_time
from . import journal as j

SESSIONS = {"asia":"Phiên Á", "london":"London", "new_york":"New York"}


def enrich(db, item):
    rid = item["id"]
    slot = db.execute("SELECT slot FROM analyst_slots WHERE run_id=?", (rid,)).fetchone()
    item["session_name"] = SESSIONS.get(slot[0].split("/")[-1]) if slot else None
    row = db.execute("SELECT payload FROM analyst_exports WHERE run_id=?", (rid,)).fetchone()
    saved = json.loads(row[0]) if row else {}
    snap = db.execute("SELECT data FROM snapshots WHERE run_id=?", (rid,)).fetchone()
    snapshot = json.loads(snap[0]) if snap else {}
    packet = saved.get("packet") or snapshot.get("legacy_packet") or {}
    if packet.get("contract")=="v2":
        from .skill_v2 import review
        item["review"]=review(saved)
    analysis = saved.get("analysis") or {}
    frames = snapshot.get("frames",{})
    item["context"] = dict(price=packet.get("price"),bull=analysis.get("bull"),bear=analysis.get("bear"),
        profiles=packet.get("tick_volume",{}),atr=frames.get("H1",{}).get("atr14"),
        gaps={tf:f["unexpected_gaps"] for tf,f in frames.items() if f.get("unexpected_gaps")},
        breaks={tf:f["scheduled_breaks"] for tf,f in frames.items() if f.get("scheduled_breaks")},
        zones={z["zone_id"]:z["role"] for z in packet.get("zones",{}).values() if "zone_id" in z})
    for scenario in item["tracking"]:
        events = db.execute("SELECT kind,at FROM scenario_events WHERE scenario_id=? ORDER BY at,rowid",
                            (scenario["id"],)).fetchall()
        scenario["milestones"] = {e[0]:e[1] for e in events if e[0] in ("testing","confirmed")}
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='analyst_excursions'").fetchone():
            continue
        metric = db.execute("SELECT mfe,mae FROM analyst_excursions WHERE scenario_id=?",
                            (scenario["id"],)).fetchone()
        if metric and not scenario["gap"]:
            scenario.update(dict(metric))
    if item["mode"]!="current" or item["source"]!="mt5:XAUUSDm":
        return
    try:
        with closing(sqlite3.connect(j.FEED.as_uri()+"?mode=ro",uri=True,timeout=1)) as feed:
            feed.row_factory = sqlite3.Row
            feed.execute("BEGIN")
            update = market_update(feed,item,datetime.now(UTC))
            if update:
                item["update"] = update
    except sqlite3.Error:
        item["update"] = None


def market_update(feed,item,now):
    cutoff = parse(item["as_of"])
    published = parse(item["published"])
    if now < published or now-cutoff>timedelta(hours=24):
        return
    symbol = item["briefing"]["symbol"]
    bars = feed.execute("""SELECT open_time,close_time,high,low,close FROM candles
        WHERE symbol=? AND timeframe='M1' AND source=? AND open_time>=? AND close_time<=?
        ORDER BY open_time""",(symbol,item["source"],published.isoformat(),now.isoformat())).fetchall()
    if not bars:
        return
    last = bars[-1]
    first = published.replace(second=0,microsecond=0)
    if first < published:
        first += timedelta(minutes=1)
    complete = not any(has_trading_time(a,parse(b["open_time"])) for a,b in zip(
        [first]+[parse(m["close_time"]) for m in bars[:-1]],bars))
    hourly = feed.execute("""SELECT close FROM candles WHERE symbol=? AND source=? AND timeframe='H1'
        AND close_time>? AND close_time<=?""",(symbol,item["source"],published.isoformat(),last["close_time"])).fetchall()
    zones = {}
    for z in item["briefing"]["zones"]:
        role = item["context"]["zones"].get(z["id"])
        touched = any(b["high"]>=z["low"] and b["low"]<=z["high"] for b in bars)
        broken = any((role=="support" and h[0]<z["low"]) or
                     (role=="resistance" and h[0]>z["high"]) for h in hourly)
        zones[z["id"]] = "broken" if broken else "tested" if touched else "untested" if complete else "unknown"
    return dict(price=last["close"],at=last["close_time"],zones=zones,complete=complete,
                stale=now-parse(last["close_time"])>timedelta(minutes=7))
