"""Chronological M15/H1 evaluation. A close cannot retroactively validate a wick."""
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
    if matches(s.invalidate):
        return ["ambiguous" if hit else "invalidated"]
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
            # Keep the verified prefix, including any earlier valid confirmations.
            event = db.execute("""SELECT at,details FROM scenario_events WHERE scenario_id=?
                AND kind IN ('gap','gap_h1','pending_data') ORDER BY at LIMIT 1""",(s.id,)).fetchone()
            if event and parse(event["at"]) > end:
                continue
            db.execute("DELETE FROM scenario_events WHERE scenario_id=? AND at>=? AND kind!='waiting'",
                       (s.id,event["at"] if event else origin.isoformat()))
            previous = db.execute("""SELECT at,kind FROM scenario_events WHERE scenario_id=?
                ORDER BY at DESC,rowid DESC LIMIT 1""",(s.id,)).fetchone()
            cursor, state, gap = parse(previous["at"]), previous["kind"], 0
        if end <= cursor:
            continue
        candles = feed.execute("""SELECT timeframe,open_time,close_time,high,low,close FROM candles
          WHERE symbol=? AND source=? AND timeframe IN ('M15','H1') AND open_time>=?
          AND close_time>? AND close_time<=? ORDER BY close_time""",
          (b.symbol,row["source"],origin.isoformat(),cursor.isoformat(),end.isoformat())).fetchall()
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

        # Exclude the partial M15 containing publication.
        first = origin.replace(minute=origin.minute//15*15, second=0, microsecond=0)
        cursor = max(cursor, first + STEP["M15"] if first < origin else first)
        for c in candles:
            if c["timeframe"] != "M15":
                continue
            start, close = parse(c["open_time"]), parse(c["close_time"])
            if start < cursor or close-start != STEP["M15"]:
                continue
            if has_trading_time(cursor, start):
                state, gap = pause(cursor+STEP["M15"],"M15"), 1
                break
            hour = hours.get(close)
            if not close.minute and close-STEP["H1"] >= origin and hour is None:
                state, gap = pause(close,"H1"), 1
                break
            for state in transitions(b,s,state,c,hour):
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
        db.execute("UPDATE scenarios SET state=?,checkpoint=?,gap=? WHERE id=?",
                   (state,cursor.isoformat(),gap,s.id))
