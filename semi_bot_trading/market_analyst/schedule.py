"""One Windows Task Scheduler tick. LIVE research only, no order or messaging clients."""
import argparse
import getpass
import json
import os
import sqlite3
import subprocess
import tomllib
from contextlib import closing
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from . import journal as j, runner, worker
from .snapshot import parse, trading_time
from .zones import build_map

SOURCE = "mt5:XAUUSDm"
ZONES = {"asia": "Asia/Ho_Chi_Minh", "london": "Europe/London", "new_york": "America/New_York"}
VN = ZoneInfo(ZONES["asia"])
MANUAL_LIMIT = 3
WINDOW = timedelta(minutes=30)
STATUS = j.ROOT / "var/market-analyst-scheduler.json"
CONFIG = j.ROOT / "config/market-analyst.toml"
TRANSIENT = {"Codex failed: network", "Codex failed: connect", "TimeoutExpired", "ConnectionError",
             "OperationalError", "stale candle"}


def calendar():
    return tomllib.loads(CONFIG.read_text(encoding="utf8"))


def slots(start, end, cfg):
    result = []
    for name, tz in ZONES.items():
        zone = ZoneInfo(tz)
        day = start.astimezone(zone).date()
        clock = time.fromisoformat(cfg["sessions"][name])
        while day <= end.astimezone(zone).date():
            due = datetime.combine(day, clock, zone).astimezone(UTC)
            if start <= due <= end:
                reason = None
                if day.weekday() >= 5 or not trading_time(due):
                    reason = "market_closed"
                if (day.isoformat() in cfg["closed_dates"] or day.strftime("%m-%d") in cfg["annual_closures"]
                        or f"{day}/{name}" in cfg["closed_slots"]):
                    reason = "holiday"
                key = f"{j.ENV}/exness/{SOURCE}/XAUUSD/{day}/{name}"
                result.append((due, key, reason))
            day += timedelta(days=1)
    return sorted(result)


def upcoming(now, cfg):
    return next((dict(at=t.isoformat(), session=k.split("/")[-1])
                 for t,k,reason in slots(now, now+timedelta(days=15), cfg)
                 if t > now and not reason), None)


def manual_used(db, now):
    prefix = str(now.astimezone(VN).date())+"-%"
    return db.execute("""SELECT count(*) FROM runs r WHERE artifact LIKE ?
        AND NOT EXISTS(SELECT 1 FROM analyst_attempts a WHERE a.run_id=r.id)""",(prefix,)).fetchone()[0]


def remaining(now):
    day = now.astimezone(VN).date()
    return sum(not (runner.OUT/f"{day}-{i:02}").exists() for i in range(1,runner.DAILY+1))


def python_map(snap):
    data = build_map(snap,intraday=True)
    return [dict(low=z["low"], high=z["high"], role=z["role"],
                 reason=data["evidence"][z["seed_ids"][0]]["reason"]) for z in data["zones"]]


def fresh(feed, now):
    stamps = {}
    for tf in ("M1","M15","H1"):
        row = feed.execute("""SELECT close_time FROM candles WHERE symbol='XAUUSD' AND source=?
            AND timeframe=? AND close_time<=? ORDER BY open_time DESC LIMIT 1""",
            (SOURCE, tf, now.isoformat())).fetchone()
        if not row:
            return None
        stamps[tf] = parse(row[0])
    cutoff = stamps["M15"]
    if (now-stamps["M1"] > timedelta(minutes=7) or now-cutoff > timedelta(minutes=20)
            or stamps["H1"] < cutoff.replace(minute=0,second=0,microsecond=0)):
        return None
    return cutoff


def reconcile(db, now):
    j.recover(db)
    for row in db.execute("""SELECT s.*,r.status,r.error FROM analyst_slots s JOIN runs r ON r.id=s.run_id
                             WHERE s.state='running'""").fetchall():
        if row["status"] == "published":
            state = "published"
        elif row["status"] == "failed":
            retry = row["attempts"] < 2 and row["error"] in TRANSIENT and now < parse(row["due"])+WINDOW
            state = "retry" if retry else "failed"
        else:
            continue
        db.execute("UPDATE analyst_slots SET state=?,reason=?,updated=? WHERE slot=?",
                   (state,row["error"],now.isoformat(),row["slot"]))


def acquire(db, now, start, cfg, cutoff):
    """Caller holds BEGIN IMMEDIATE. Claim run and session together before releasing the lock."""
    reconcile(db, now)
    stamp = now.isoformat()
    for due,key,reason in slots(start, now, cfg):
        db.execute("""INSERT OR IGNORE INTO analyst_slots(slot,due,state,reason,updated)
                      VALUES(?,?,?,?,?)""",(key,due.isoformat(),"skipped" if reason else "waiting",reason,stamp))
    pending = db.execute("SELECT * FROM analyst_slots WHERE state IN ('waiting','retry') ORDER BY due").fetchall()
    valid = {k:(t,r) for t,k,r in slots(now-WINDOW,now,cfg)}
    for row in pending:
        due, key = parse(row["due"]), row["slot"]
        if now > due+WINDOW:
            db.execute("""UPDATE analyst_slots SET state='missed',reason=coalesce(reason,'outside_window'),
                          updated=? WHERE slot=?""",(stamp,key))
            continue
        new_due, closure = valid.get(key,(None,None))
        if closure or new_due != due:
            db.execute("UPDATE analyst_slots SET state='skipped',reason=?,updated=? WHERE slot=?",
                       (closure or "schedule_changed",stamp,key))
            continue
        reason = None
        if cutoff is None or cutoff < due.replace(minute=due.minute//15*15,second=0,microsecond=0):
            reason = "awaiting_closed_candles"
        elif db.execute("SELECT 1 FROM runs WHERE status='running'").fetchone():
            reason = "worker_busy"
        if reason:
            db.execute("UPDATE analyst_slots SET reason=?,updated=? WHERE slot=?",(reason,stamp,key))
            continue
        run = j.enqueue(db,SOURCE,cutoff,"current")
        if run["status"] == "published":
            db.execute("""UPDATE analyst_slots SET state='published',run_id=?,reason='reused',updated=?
                          WHERE slot=?""",(run["id"],stamp,key))
            continue
        claimed = j.claim(db,run["id"],slot=key)
        if not claimed:
            raise RuntimeError("claim failed")
        db.execute("INSERT INTO analyst_attempts VALUES(?,?)",(run["id"],key))
        db.execute("""UPDATE analyst_slots SET state='running',run_id=?,reason=NULL,
                      attempts=attempts+1,updated=? WHERE slot=?""",(run["id"],stamp,key))
        return claimed


def read_status():
    try:
        return json.loads(STATUS.read_text(encoding="utf8"))
    except (OSError,ValueError):
        return {}


def health(db, source, now):
    from .controls import flags
    scheduled = source == SOURCE and flags()["schedule"]
    status = read_status() if scheduled else {}
    last = db.execute("""SELECT as_of,finished FROM runs WHERE source=? AND mode='current'
                       AND status='published' ORDER BY as_of DESC LIMIT 1""",(source,)).fetchone()
    latest = db.execute("""SELECT id,status,as_of,error FROM runs WHERE source=? AND mode='current'
                         AND status IN ('failed','published') ORDER BY created DESC LIMIT 1""",
                        (source,)).fetchone()
    fallback = None
    if latest and latest["status"] == "failed" and (not last or latest["as_of"]>last["as_of"]):
        row = db.execute("SELECT zones FROM analyst_maps WHERE run_id=?",(latest["id"],)).fetchone()
        if row:
            fallback = dict(as_of=latest["as_of"],zones=json.loads(row[0]))
    slot = db.execute("SELECT * FROM analyst_slots ORDER BY due DESC LIMIT 1").fetchone()
    # Derive missing sessions from the calendar even if the scheduler never wrote a slot.
    expected=[(due,key) for due,key,reason in slots(now-timedelta(days=1),now,calendar()) if not reason] if scheduled else []
    late=False
    if expected:
        due,key=expected[-1]
        slot=db.execute("SELECT * FROM analyst_slots WHERE slot=?",(key,)).fetchone()
        if not slot:
            slot=dict(slot=key,due=due.isoformat(),state="missed" if now>due+WINDOW else "waiting",reason="no_tick")
        late=now-due>timedelta(minutes=10) and slot["state"]!="published"
    age = (now-parse(last["as_of"])).total_seconds() if last else None
    budget = remaining(now)
    from .operations import backup_status
    return dict(environment=j.ENV,late=late,market_open=trading_time(now),backup=backup_status(now),
                source=source, scheduled=scheduled, checked=status.get("checked"),
                scheduler_error=status.get("error"), next=upcoming(now,calendar()) if scheduled else None,
                slot=dict(slot) if slot and scheduled else None, remaining=budget,
                manual_remaining=min(budget,max(0,MANUAL_LIMIT-manual_used(db,now))),
                last_success=dict(last) if last else None, age_seconds=age,
                latency_seconds=(parse(last["finished"])-parse(last["as_of"])).total_seconds() if last else None,
                error=latest["error"] if latest else None, python_map=fallback)


def tick(now):
    from .controls import flags, halted
    if j.ENV != "LIVE" or not flags()["schedule"]:
        return
    if not j.DB.is_file():
        raise RuntimeError("Missing LIVE journal")
    cfg = calendar()
    prior = read_status().get("checked")
    start = min(parse(prior),now-WINDOW) if prior else now-WINDOW
    due = slots(start,now,cfg)
    cutoff = None
    if any(not reason and now-d <= WINDOW for d,_,reason in due):
        with closing(worker.feed()) as feed:
            cutoff = fresh(feed,now)
    with j.connect(write=True) as db:
        locked=halted(db)
        job = None if locked else acquire(db,now,start,cfg,cutoff)
    if locked:
        worker.catch_up()
        raise RuntimeError("Integrity review required")
    if job:
        try:
            worker.run_claimed(job)
        finally:
            with j.connect(write=True) as db:
                reconcile(db,datetime.now(UTC))
    worker.catch_up()


def diagnose(now):
    cfg = calendar()
    with closing(worker.feed()) as feed:
        cutoff = fresh(feed,now)
    try:
        runner.login()
        login = "ok"
    except (OSError,RuntimeError,subprocess.TimeoutExpired) as exc:
        login = str(exc) if isinstance(exc,RuntimeError) else type(exc).__name__
    return dict(user=getpass.getuser(),time=now.isoformat(),next=upcoming(now,cfg),
                remaining=remaining(now),login=login,fresh_close=cutoff.isoformat() if cutoff else None,
                due=[(k,r) for t,k,r in slots(now-WINDOW,now,cfg)])


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run",action="store_true")
    mode.add_argument("--tick",action="store_true")
    mode.add_argument("--probe",action="store_true")
    args = parser.parse_args()
    if j.ENV != "LIVE":
        raise RuntimeError("LIVE checkout required")
    now = datetime.now(UTC)
    if not args.tick:
        report = diagnose(now)
        if args.probe:
            runner.write(STATUS.with_name("market-analyst-probe.json"),report)
        else:
            print(j.encode(report))
        return int(report["login"]!="ok")
    status = dict(user=getpass.getuser(),checked=now.isoformat())
    try:
        tick(now)
    except Exception as exc:
        status["error"] = str(exc)[:120] if isinstance(exc,RuntimeError) else type(exc).__name__
        if isinstance(exc, sqlite3.Error):
            status["checked"] = read_status().get("checked") or (now-WINDOW).isoformat()
    tmp = STATUS.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(j.encode(status),encoding="utf8")
    tmp.replace(STATUS)
    return int("error" in status)


if __name__=="__main__":
    raise SystemExit(main())
