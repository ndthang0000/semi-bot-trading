"""Single-pass Analyst worker, also used by the manual CLI."""
import json
import sqlite3
import sys
import logging
from contextlib import closing
from datetime import UTC, datetime, timedelta

from . import journal as j, runner
from .snapshot import build_snapshot, parse
from .tracker import track


def feed():
    db = sqlite3.connect(j.FEED.resolve().as_uri()+"?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    db.execute("BEGIN")
    return db


def catch_up():
    with closing(feed()) as candles, j.connect(write=True) as db:
        if not db.execute("""SELECT 1 FROM analyst_incidents i WHERE scope='data'
                AND NOT EXISTS(SELECT 1 FROM analyst_resolutions r WHERE r.id=i.id)""").fetchone():
            track(db, candles)
    repair_exports()


def repair_exports(only=None):
    with j.connect() as db:
        rows = db.execute("""SELECT r.id,r.artifact,e.error FROM analyst_exports e JOIN runs r
            ON e.run_id=r.id WHERE r.status='published' AND r.artifact IS NOT NULL
            AND (? IS NULL OR r.id=?)""",(only,only)).fetchall()
    for row in rows:
        folder = runner.OUT/row["artifact"]
        if folder.resolve().parent != runner.OUT.resolve():
            raise ValueError("invalid report directory")
        if (not row["error"] and (folder/"approved.json").is_file()
                and (folder/"briefing.md").is_file()):
            continue
        # Serialize repairs by the scheduler and the API worker.
        with j.connect(write=True) as db:
            payload = db.execute("SELECT payload FROM analyst_exports WHERE run_id=?",(row["id"],)).fetchone()[0]
            try:
                folder.mkdir(parents=True,exist_ok=True)
                runner.export(folder,json.loads(payload))
                error = None
            except (OSError, ValueError, KeyError) as exc:
                error = type(exc).__name__
                logging.warning("Export unavailable for %s: %s",row["id"],error)
            db.execute("UPDATE analyst_exports SET error=? WHERE run_id=?",(error,row["id"]))


def work(rid=None):
    from .controls import flags, halted
    if not flags()["module"]:
        raise RuntimeError("Analyst disabled")
    if not j.ROOT.name.lower().endswith("-dev"):
        raise RuntimeError("DEV checkout required")
    with j.connect(write=True) as db:
        if halted(db):
            return
        run = j.claim(db, rid)
    if not run:
        return
    return run_claimed(run)


def run_claimed(run):
    rid = run["id"]

    def started(folder, metadata):
        from .evaluation import fingerprint
        with j.connect(write=True) as db:
            if db.execute("SELECT 1 FROM analyst_study").fetchone():
                metadata["version"] = fingerprint()[0] if version["variant"]=="v1" else version["versions"]["comparison"]
            metadata.update(version["versions"])
            meta = json.loads(db.execute("SELECT metadata FROM runs WHERE id=?", (rid,)).fetchone()[0])
            db.execute("UPDATE runs SET artifact=?,metadata=? WHERE id=?",
                       (folder.name,j.encode(meta | metadata),rid))

    def publish(item):
        from .controls import flags
        if not flags()["module"] or (j.ENV=="LIVE" and not flags()["schedule"]):
            raise RuntimeError("Analyst disabled")
        with j.connect(write=True) as db:
            # The scheduler may have been asleep over the preceding scenario's close.
            # Refresh events before deriving lineage; journal.publish filters by time.
            if db.execute("SELECT 1 FROM scenarios WHERE state IN ('waiting','approaching','testing','confirmed','pending_data','incomplete')").fetchone():
                with closing(feed()) as candles:
                    track(db,candles)
            j.publish(db,rid,item)

    try:
        if j.ENV == "LIVE":
            from .controls import flags
            with j.connect() as db:
                scheduled = db.execute("SELECT 1 FROM analyst_attempts WHERE run_id=?", (rid,)).fetchone()
            if not scheduled or not flags()["schedule"] or run["mode"] != "current" or run["source"] != "mt5:XAUUSDm":
                raise RuntimeError("Expected a scheduled LIVE run")
        from .operations import pin,manifest
        from .controls import halted
        with j.connect(write=True) as db:
            if halted(db): raise RuntimeError("Integrity review required")
            version=pin(db,rid)
            if version["versions"]["comparison"]!=manifest(version["variant"])["versions"]["comparison"]:
                raise RuntimeError("Method changed after claim")
        t = parse(run["as_of"])
        if run["mode"] == "current" and datetime.now(UTC)-t > timedelta(minutes=20):
            raise RuntimeError("stale candle")
        with closing(feed()) as candles:
            snap = build_snapshot(candles,t,source=run["source"],environment=j.ENV)
        with j.connect(write=True) as db:
            j.save_snapshot(db,rid,snap)
        if snap["blockers"]:
            raise RuntimeError("blocked: " + ", ".join(snap["blockers"]))
        if run["mode"] == "current":
            from .schedule import python_map
            areas = python_map(snap)
            with j.connect(write=True) as db:
                db.execute("INSERT INTO analyst_maps VALUES(?,?)",(rid,j.encode(areas)))
        from .schedule import manual_used, MANUAL_LIMIT
        with j.connect() as db:
            scheduled = db.execute("SELECT 1 FROM analyst_attempts WHERE run_id=?", (rid,)).fetchone()
            if not scheduled and manual_used(db,datetime.now(UTC)) >= MANUAL_LIMIT:
                raise RuntimeError("daily manual budget exhausted")
        return runner.execute(snap,replay=run["mode"]=="replay",on_start=started,on_publish=publish,variant=version["variant"])
    except Exception as exc:
        reason = str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__
        with j.connect(write=True) as db:
            row = db.execute("SELECT artifact,metadata,status FROM runs WHERE id=?",(rid,)).fetchone()
            if row["status"]=="published":
                db.execute("UPDATE analyst_exports SET error=? WHERE run_id=?",(type(exc).__name__,rid))
                logging.warning("Report %s committed, export pending",rid)
                return f"Published {rid}, export pending"
            meta = json.loads(row["metadata"] or "{}")
            if row["artifact"]:
                failure = runner.OUT / row["artifact"] / "failed.json"
                if failure.is_file():
                    try:
                        record = json.loads(failure.read_text(encoding="utf8"))
                        meta.update({k:record[k] for k in ("usage","model") if k in record})
                        if "validation_reason" in record:
                            reason = "validation: " + record["validation_reason"]
                    except (OSError,ValueError,TypeError):
                        pass
            db.execute("""UPDATE runs SET status='failed',finished=?,error=?,metadata=?
                        WHERE id=? AND status='running'""",(j.now(),reason[:160],j.encode(meta),rid))
        raise


def manual(source, cutoff):
    from .controls import flags, halted
    if j.ENV != "DEV":
        raise RuntimeError("DEV checkout required")
    with j.connect(write=True) as db:
        if not flags()["module"] or halted(db):
            raise RuntimeError("Analyst disabled")
        run = j.enqueue(db,source,cutoff)
    if run["status"] == "published":
        repair_exports(run["id"])
        return runner.OUT/run["artifact"]/"briefing.md"
    result = work(run["id"])
    catch_up()
    return result or f"Queued or running: {run['id']}"


def import_history():
    # Only import the five validated pre-journal artifacts. Never invent original snapshots.
    for index in range(1,6):
        folder = runner.OUT/f"2026-12-13-{index:02}"
        item = json.loads((folder/"approved.json").read_text(encoding="utf8"))
        runner.validate(json.dumps(item["analysis"]),item["packet"],datetime.now(UTC))
        with j.connect(write=True) as db:
            run = j.enqueue(db,item["source"],parse(item["as_of"]))
            if run["status"] == "published":
                continue
            if not j.claim(db,run["id"]):
                raise RuntimeError("worker busy")
            db.execute("UPDATE runs SET artifact=? WHERE id=?",(folder.name,run["id"]))
            db.execute("INSERT INTO snapshots VALUES(?,?,?)",
                       (run["id"],item["snapshot_hash"],j.encode({"legacy_packet":item["packet"]})))
            j.publish(db,run["id"],item,legacy=True)


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["--import-history"]:
            import_history()
        elif sys.argv[1:] != ["--track-only"]:
            work()
    finally:
        catch_up()
