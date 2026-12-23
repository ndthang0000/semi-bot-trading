"""Chronological M15/H1 evaluation. A close cannot retroactively validate a wick."""
import json
from datetime import UTC, datetime

from .journal import encode
from .schemas import Briefing
from .snapshot import STEP, has_trading_time, parse

ACTIVE = ("waiting", "approaching", "testing", "confirmed")


def transitions(b, s, state, bar, hourly):
    z = next(z for z in b.zones if z.id == s.zone_id)
    low, high = bar["low"], bar["high"]

    def matches(cond):
        candle = hourly if cond.tf == "H1" else bar
        if candle is None:
            return False
        level = b.levels[cond.ref]
        return candle["close"] > level if cond.op == "close_above" else candle["close"] < level

    up = s.confirm.op == "close_above"
    target = b.levels[s.objective_ids[0]]
    hit = high >= target if up else low <= target
    if state in ("confirmed","testing") and matches(s.invalidate):
        return ["ambiguous" if hit and state=="confirmed" else "invalidated"]
    if state == "confirmed":
        return ["completed"] if hit else []
    steps = []
    if state != "testing":
        if high >= z.low and low <= z.high:
            steps.append("testing")
        elif state == "waiting" and max(z.low-high, low-z.high) <= z.high-z.low:
            return ["approaching"]
        else:
            return []
    if matches(s.invalidate):
        return steps + ["invalidated"]
    if matches(s.confirm):
        steps.append("confirmed")
    return steps


def track(db, feed, until=None):
    until = min(until or datetime.now(UTC), datetime.now(UTC))
    rows = db.execute("""SELECT s.*,b.data,b.published,r.source,r.mode FROM scenarios s
        JOIN briefings b ON b.id=s.briefing_id JOIN runs r ON r.id=b.id
        WHERE s.state IN (?,?,?,?,'pending_data','incomplete') OR s.gap=1""", ACTIVE).fetchall()
    for row in rows:
        b = Briefing.model_validate_json(row["data"])
        s = next(x for x in b.scenarios if x.id == row["id"])
        state, cursor, gap = row["state"], parse(row["checkpoint"]), row["gap"]
        origin = b.as_of_utc if b.replay else parse(row["published"])
        end = min(until, s.expires_at_utc)
        if end <= origin:
            continue
        if gap or state in ("pending_data","incomplete"):
            # A late H1 can change the outcome of the M15 at that same close.
            # Rebuild from the same source after backfill.
            event = db.execute("""SELECT at,details FROM scenario_events WHERE scenario_id=?
                AND kind IN ('gap','gap_h1','pending_data') ORDER BY at LIMIT 1""",(s.id,)).fetchone()
            if event and parse(event["at"]) > end:
                continue
            # Rebuild the short horizon from origin. A touch may be timestamped
            # inside an M15 bar, so an event time is not a safe bar checkpoint.
            db.execute("DELETE FROM scenario_events WHERE scenario_id=? AND kind!='waiting'",(s.id,))
            cursor, state, gap = origin, "waiting", 0
        if end <= cursor:
            continue
        candles = feed.execute("""SELECT timeframe,open_time,close_time,high,low,close FROM candles
          WHERE symbol=? AND source=? AND timeframe IN ('M15','H1') AND open_time>=? AND open_time<?
          AND close_time>? AND close_time<=? ORDER BY close_time""",
          (b.symbol,row["source"],(cursor-STEP["H1"]).isoformat(),end.isoformat(),cursor.isoformat(),end.isoformat())).fetchall()
        hours = {parse(c["close_time"]): c for c in candles if c["timeframe"] == "H1"}

        def emit(at, kind, **details):
            db.execute("INSERT OR IGNORE INTO scenario_events VALUES(?,?,?,?)",
                       (s.id,at.isoformat(),kind,encode(details)))

        def pause(expected, tf):
            # No scoring while waiting. Long outages remain repairable on backfill.
            delayed = until-expected >= 2*STEP["M15"]
            kind = ("gap_h1" if tf=="H1" else "gap") if delayed else "pending_data"
            emit(expected,kind,tf=tf,since=cursor.isoformat())
            return "incomplete" if delayed else "pending_data"

        zone = next(z for z in b.zones if z.id == s.zone_id)
        minutes = {}
        if not b.replay:
            for m in feed.execute("""SELECT open_time,close_time,high,low FROM candles
                  WHERE symbol=? AND source=? AND timeframe='M1' AND open_time>=? AND open_time<?
                  AND close_time<=? ORDER BY open_time""",
                  (b.symbol,row["source"],cursor.isoformat(),end.isoformat(),end.isoformat())):
                t = parse(m["open_time"])
                if parse(m["close_time"]) == t+STEP["M1"]:
                    minutes.setdefault(t.replace(minute=t.minute//15*15),[]).append(m)
        for c in candles:
            if c["timeframe"] != "M15":
                continue
            start, close = parse(c["open_time"]), parse(c["close_time"])
            if close <= cursor or close-start != STEP["M15"]:
                continue
            if has_trading_time(cursor, start):
                state, gap = pause(cursor+STEP["M15"],"M15"), 1
                break
            hour = hours.get(close)
            if not close.minute and hour is None:
                state, gap = pause(close,"H1"), 1
                break
            parts = minutes.get(start,[])
            partial = start < origin
            if partial:
                # Never use a wick from the publication minute. Missing M1
                # history cannot establish a touch, but a closed print can.
                first = origin.replace(second=0,microsecond=0)
                if first < origin:
                    first += STEP["M1"]
                if len(parts) != (close-first)//STEP["M1"]:
                    state, gap = pause(close,"M1"), 1
                    break
                c = dict(c,high=max([c["close"]]+[m["high"] for m in parts]),
                         low=min([c["close"]]+[m["low"] for m in parts]))
            for state in transitions(b,s,state,c,hour):
                if state=="testing" and (partial or len(parts)==15):
                    touch = next((m for m in parts if m["high"]>=zone.low and m["low"]<=zone.high),None)
                    if touch:
                        emit(parse(touch["close_time"]),state,tf="M1",open_time=touch["open_time"])
                        continue
                emit(close,state,close=c["close"],incomplete=bool(gap))
            cursor = close
            if state not in ACTIVE:
                break
        if state in ACTIVE:
            complete = end.replace(minute=end.minute//15*15,second=0,microsecond=0)
            if has_trading_time(cursor,complete):
                state, gap = pause(cursor+STEP["M15"],"M15"), 1
            elif end == s.expires_at_utc:
                state, cursor = "expired", end
                emit(end,state,incomplete=False)
        confirmation = db.execute("SELECT at,details FROM scenario_events WHERE scenario_id=? AND kind='confirmed'",
                                  (s.id,)).fetchone()
        if confirmation and not gap:
            basis = json.loads(confirmation["details"])["close"]
            hi,lo = feed.execute("""SELECT max(high),min(low) FROM candles WHERE symbol=? AND source=?
                AND timeframe='M15' AND open_time>=? AND open_time<? AND close_time<=?""",
                (b.symbol,row["source"],confirmation["at"],cursor.isoformat(),cursor.isoformat())).fetchone()
            if hi is not None:
                up = s.confirm.op=="close_above"
                favorable, adverse = (hi-basis,basis-lo) if up else (basis-lo,hi-basis)
                db.execute("INSERT OR REPLACE INTO analyst_excursions VALUES(?,?,?)",
                           (s.id,round(max(0,favorable),4),round(max(0,adverse),4)))
        db.execute("UPDATE scenarios SET state=?,checkpoint=?,gap=? WHERE id=?",
                   (state,cursor.isoformat(),gap,s.id))
