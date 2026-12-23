"""One-time guarded Phase 8.1 to 8.2 tracker replay and study upgrade."""
import argparse
import json
import sqlite3
from contextlib import closing
from datetime import UTC,datetime
from pathlib import Path

from semi_bot_trading.market_analyst import assessment, evaluation as e, journal as j, tracker, worker


def require(condition,message):
    if not condition:
        raise ValueError(message)


def upgrade(db,feed):
    old = dict(db.execute("SELECT * FROM analyst_study").fetchone())
    version,manifest = e.fingerprint()
    if old["version"]==version:
        return {"version":version,"already_applied":True}
    require(old["version"].startswith("d5733ed58006"),"Unexpected baseline")
    require(not db.execute("SELECT 1 FROM analyst_calls WHERE status!='ok'").fetchone(),"Incomplete trial")
    require(not db.execute("SELECT 1 FROM runs WHERE status IN ('queued','running')").fetchone(),"Busy")
    cases = list(db.execute("SELECT * FROM analyst_cases"))
    require(len(cases)==8,"Unexpected holdout count")
    for case in cases:
        snap=e.fixture_snapshot(json.loads(case["chart"]))
        data=e.packet(snap,e.build_map(snap),None)
        require(snap["data_hash"]==case["snapshot_hash"] and j.encode(data)==case["packet"]
                and j.encode(e.card(data,None))==case["baseline"],"Frozen case changed")
        for call in db.execute("SELECT * FROM analyst_calls WHERE sample=?",(case["id"],)):
            require(call["role"]!="chief" and e.digest(e.prompt(data,call["role"],{}))==call["input_hash"],
                    "Trial prompt changed")
            require(j.encode(e.card(data,json.loads(call["answer"])))==call["card"],"Trial output changed")
    now = datetime.now(UTC)
    observations,missed = assessment.observe(db,now)
    require(len(observations)==3 and not missed,"Expected three Monday publications")
    db.execute("CREATE TABLE analyst_phase81_manifest AS SELECT * FROM analyst_study")
    db.execute("CREATE TABLE analyst_phase81_events AS SELECT * FROM scenario_events")
    db.execute("CREATE TABLE analyst_phase81_states AS SELECT * FROM scenarios")
    for o in observations:
        db.execute("INSERT INTO analyst_previous_observations VALUES(?,?,?)",(o["id"],o["as_of"],old["version"]))
        for row in db.execute("SELECT s.id,b.published FROM scenarios s JOIN briefings b ON s.briefing_id=b.id WHERE b.id=?",(o["id"],)).fetchall():
            db.execute("DELETE FROM scenario_events WHERE scenario_id=? AND kind!='waiting'",(row["id"],))
            db.execute("UPDATE scenarios SET state='waiting',gap=0,checkpoint=? WHERE id=?",(row["published"],row["id"]))
    require(not db.execute("""SELECT 1 FROM scenarios WHERE briefing_id NOT IN
        (SELECT id FROM analyst_previous_observations) AND (gap=1 OR state IN
        ('waiting','approaching','testing','confirmed','pending_data','incomplete'))""").fetchone(),"Unrelated pending scenario")
    tracker.track(db,feed,now)
    def timeline():
        return [tuple(x) for x in db.execute("""SELECT s.id,e.at,e.kind,s.state,s.gap FROM scenarios s
             JOIN analyst_previous_observations p ON p.id=s.briefing_id JOIN scenario_events e ON s.id=e.scenario_id
             ORDER BY s.id,e.at,e.rowid""")]
    events=timeline()
    require(len({x[0] for x in events})==4 and not any(x[4] for x in events),"Unexpected scenario set")
    for sid in {x[0] for x in events}:
        kinds=[x[2] for x in events if x[0]==sid]
        if "invalidated" in kinds or "confirmed" in kinds:
            require(len(kinds)>1 and "testing" in kinds,"Missing touch")
    tracker.track(db,feed,now)
    require(timeline()==events,"Replay not stable")
    db.execute("UPDATE analyst_study SET version=?,started=?,manifest=? WHERE id=1",
               (version,now.isoformat(),j.encode(manifest)))
    return dict(version=version,events=events)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply",action="store_true")
    args=parser.parse_args()
    if not j.ROOT.name.endswith("-dev"):
        raise RuntimeError("DEV only")
    folder=j.ROOT/"var/phase82"
    folder.mkdir(exist_ok=True)
    target=folder/("before-"+datetime.now(UTC).strftime("%Y%m%d%H%M%S")+".sqlite3" if args.apply else "trial.sqlite3")
    if not args.apply:
        target=folder/("trial-"+datetime.now(UTC).strftime("%Y%m%d%H%M%S")+".sqlite3")
    target.touch(exist_ok=False)
    with closing(sqlite3.connect(j.DB.as_uri()+"?mode=ro",uri=True)) as src, closing(sqlite3.connect(target)) as dest:
        src.backup(dest)
        require(dest.execute("PRAGMA integrity_check").fetchone()[0]=="ok","Backup invalid")
    with closing(worker.feed()) as feed,j.connect(j.DB if args.apply else target,write=True) as db:
        result=upgrade(db,feed)
    (folder/("applied.json" if args.apply else "trial.json")).write_text(j.encode(result))
    print(result)


if __name__=="__main__":
    main()
