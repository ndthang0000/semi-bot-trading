"""Local operator CLI. No trading connection or model calls."""

import argparse
import shutil
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from scripts.analyst_backup import copy_checked
from semi_bot_trading.market_analyst import controls, evaluation, runner
from semi_bot_trading.market_analyst import journal as j
from semi_bot_trading.market_analyst import operations as ops


def backup():
    folder = j.DB.parent / "analyst-backups"
    folder.mkdir(exist_ok=True)
    stamp = datetime.now(UTC)
    stage = folder / stamp.strftime("verified-%Y%m%dT%H%M%S%fZ")
    stage.mkdir()
    archive = stage / "journal.sqlite3"
    copy_checked(j.DB, archive)
    files = {}
    with closing(sqlite3.connect(archive.as_uri() + "?mode=ro", uri=True)) as db:
        ids = db.execute(
            "SELECT r.id,r.artifact,b.data FROM runs r JOIN briefings b USING(id) WHERE r.status='published'"
        ).fetchall()
        for rid, artifact, body in ids:
            if not artifact:
                continue
            src = (runner.OUT / artifact).resolve()
            if src.parent != runner.OUT.resolve():
                raise ValueError("Unexpected artifact location")
            for name in ("approved.json", "briefing.md"):
                file = src / name
                if not file.is_file() or file.is_symlink():
                    raise ValueError(f"Missing original {rid} {name}")
                dst = stage / artifact / name
                dst.parent.mkdir(exist_ok=True)
                shutil.copyfile(file, dst)
                if dst.read_bytes() != file.read_bytes():
                    raise IOError("Report copy mismatch")
                files[dst.relative_to(stage).as_posix()] = ops.digest(dst.read_bytes())
    # Verify restoration away from the active journal, without replacing any database.
    import tempfile

    with tempfile.TemporaryDirectory(dir=stage) as tmp:
        restored = Path(tmp) / "restore.sqlite3"
        copy_checked(archive, restored)
        with closing(sqlite3.connect(restored)) as db:
            if db.execute("SELECT count(*) FROM briefings").fetchone()[0] != len(ids):
                raise ValueError("Incomplete backup")
    result = dict(checked=j.now(), reports=len(ids), directory=stage.name)
    runner.write(
        stage / "manifest.json",
        dict(
            **result,
            files=files,
            journal=ops.digest(archive.read_bytes()),
            flags=controls.flags(),
            versions=ops.manifest("v1")["versions"],
        ),
    )
    runner.write(folder / "health.json", result)
    print(result)
    return stage


def install():
    backup()
    with j.connect(write=True) as db:
        if db.execute(
            "SELECT 1 FROM runs WHERE status IN ('queued','running')"
        ).fetchone():
            raise RuntimeError("Wait for current run")
        db.execute(
            "CREATE TABLE IF NOT EXISTS analyst_study_history(version TEXT PRIMARY KEY,started TEXT,manifest TEXT)"
        )
        study = db.execute("SELECT * FROM analyst_study").fetchone()
        if (
            study
            and not db.execute(
                "SELECT 1 FROM analyst_migrations WHERE name='9-versions'"
            ).fetchone()
        ):
            version, hashes = evaluation.fingerprint()
            db.execute(
                "INSERT OR IGNORE INTO analyst_study_history SELECT version,started,manifest FROM analyst_study"
            )
            db.execute("""INSERT OR IGNORE INTO analyst_previous_observations
                SELECT r.id,r.as_of,coalesce(json_extract(r.metadata,'$.version'),'legacy')
                FROM runs r JOIN analyst_slots s ON s.run_id=r.id WHERE r.mode='current' AND r.status='published'""")
            # Keep the legacy blind study and sample results frozen on DEV.
            if j.ENV == "LIVE":
                db.execute(
                    "UPDATE analyst_study SET version=?,started=?,manifest=? WHERE id=1",
                    (version, j.now(), j.encode(hashes)),
                )
            db.execute(
                "INSERT INTO analyst_migrations VALUES('9-versions',?)", (j.now(),)
            )


def main():
    if not j.ENV or not j.DB.is_file():
        raise SystemExit("Missing local journal")
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=["install", "backup", "list", "open", "resolve"])
    p.add_argument("--scope", choices=["publication", "data"], default="publication")
    p.add_argument("--reason", default="")
    p.add_argument("--id")
    args = p.parse_args()
    if args.action == "install":
        install()
    elif args.action == "backup":
        backup()
    else:
        with j.connect(write=True) as db:
            if args.action == "open":
                print(ops.open_incident(db, args.reason, args.scope))
            elif args.action == "resolve":
                if db.execute("SELECT 1 FROM runs WHERE status='running'").fetchone():
                    raise RuntimeError("Wait for worker")
                if not db.execute("SELECT 1 FROM analyst_migrations WHERE name='9'").fetchone():
                    raise RuntimeError("Run migration first")
                if j.ENV=="LIVE":
                    from semi_bot_trading.market_analyst import worker, schedule
                    with closing(worker.feed()) as feed:
                        if not schedule.fresh(feed, datetime.now(UTC)):
                            raise RuntimeError("Verify fresh XAUUSDm data before recovery")
                ops.resolve(db, args.id, args.reason)
            else:
                for row in db.execute(
                    "SELECT * FROM analyst_incidents LEFT JOIN analyst_resolutions USING(id)"
                ):
                    print(dict(row))


if __name__ == "__main__":
    main()
