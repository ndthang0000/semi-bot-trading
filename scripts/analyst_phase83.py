"""Offline one-way import. Stop both API writers and scheduled Analyst tasks first."""
import hashlib
import json
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

from scripts.analyst_backup import copy_checked
from semi_bot_trading.market_analyst import journal as j, runner, evaluation


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def migrate(source, target, output, version, manifest):
    if target.exists() or output.exists():
        raise FileExistsError("Refusing to overwrite a LIVE journal or report directory")
    artifacts = source.parent / "market-analyst-briefings"
    if not artifacts.is_dir():
        raise ValueError("Missing DEV artifacts")
    stage = target.with_suffix(".staging")
    pending = output.with_suffix(".staging")
    copy_checked(source, stage)
    shutil.copytree(artifacts, pending)
    files = {p.relative_to(artifacts): digest(p) for p in artifacts.rglob("*") if p.is_file()}
    if files != {p.relative_to(pending): digest(p) for p in pending.rglob("*") if p.is_file()}:
        raise ValueError("Report file mismatch")
    counts = {}
    with closing(sqlite3.connect(stage, uri=True)) as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("ATTACH DATABASE ? AS original", (source.as_uri()+"?mode=ro",))
        if db.execute("SELECT 1 FROM runs WHERE status IN ('running','queued')").fetchone():
            raise ValueError("Pending analyst jobs")
        if db.execute("SELECT 1 FROM analyst_slots WHERE state IN ('running','waiting','retry')").fetchone():
            raise ValueError("Pending scheduled sessions")
        for (name,) in db.execute("SELECT name FROM original.sqlite_master WHERE type='table'"):
            if not name.replace("_","").isalnum():
                raise ValueError("Unexpected table")
            query = f'SELECT * FROM {{}}."{name}" ORDER BY rowid'
            rows = db.execute(query.format("original")).fetchall()
            if rows != db.execute(query.format("main")).fetchall():
                raise ValueError("Table mismatch: "+name)
            counts[name] = len(rows)
        db.execute("DETACH DATABASE original")
        with db:
            db.execute("CREATE TABLE analyst_phase82_manifest AS SELECT * FROM analyst_study")
            db.execute("""INSERT OR IGNORE INTO analyst_previous_observations
                SELECT r.id,r.as_of,s.version FROM runs r JOIN analyst_slots a ON a.run_id=r.id
                CROSS JOIN analyst_study s WHERE r.mode='current' AND r.status='published'
                AND json_extract(r.metadata,'$.version')=s.version""")
            db.execute("UPDATE analyst_study SET version=?,started=?,manifest=? WHERE id=1",
                       (version,j.now(),j.encode(manifest)))
        if db.execute("PRAGMA integrity_check").fetchall()!=[("ok",)] or db.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("Invalid imported database")
    pending.rename(output)
    stage.rename(target)
    return dict(tables=counts, files=len(files), version=version)


if __name__ == "__main__":
    if j.ENV != "LIVE":
        raise SystemExit("Run from LIVE only")
    source = j.ROOT.with_name("semi-bot-trading-dev") / "var/market-analyst-dev.sqlite3"
    print(json.dumps(migrate(source, j.DB, runner.OUT, *evaluation.fingerprint()), indent=2))
