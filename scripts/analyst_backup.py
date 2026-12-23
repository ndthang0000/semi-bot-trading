"""Online SQLite backup. Refuse overwrites or paths outside the local backup directory."""
import argparse
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from semi_bot_trading.market_analyst.journal import DB, ROOT


def copy_checked(source, target):
    with closing(sqlite3.connect(source.resolve().as_uri()+"?mode=ro",uri=True)) as src:
        if src.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("SQLite integrity check failed")
        src.execute("SELECT id FROM briefings LIMIT 1")
        src.execute("SELECT id FROM runs LIMIT 1")
        target.touch(exist_ok=False)
        with closing(sqlite3.connect(target)) as dest:
            src.backup(dest)
            if dest.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError("Backup validation failed")
            if dest.execute("PRAGMA foreign_key_check").fetchone():
                raise ValueError("Invalid references")
    print(target)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--restore-copy",type=Path,help="Prepare a separate checked copy for offline recovery")
    args = parser.parse_args()
    if ROOT.name.lower() != "semi-bot-trading" and not ROOT.name.lower().endswith("-dev"):
        raise RuntimeError("Unknown checkout")
    folder = DB.parent/"analyst-backups"
    folder.mkdir(parents=True,exist_ok=True)
    if args.restore_copy:
        source = args.restore_copy.resolve()
        if source.parent != folder.resolve() or source.suffix != ".sqlite3":
            raise ValueError("Use a local journal backup")
        copy_checked(source,DB.with_suffix(datetime.now(UTC).strftime(".recovered-%Y%m%dT%H%M%SZ.sqlite3")))
    else:
        copy_checked(DB,folder/datetime.now(UTC).strftime("journal-%Y%m%dT%H%M%SZ.sqlite3"))


if __name__=="__main__":
    main()
