"""Offline Phase 8.4 audit. Run with the LIVE interpreter and module path as documented in phase84-audit.md."""

import csv
import datetime as dt
import hashlib
import json
import re
import shutil
import sqlite3
import statistics
from contextlib import closing
from pathlib import Path

import MetaTrader5 as mt
from fastapi import FastAPI
from fastapi.testclient import TestClient

from scripts.analyst_backup import copy_checked
from semi_bot_trading import analyst_reader
from semi_bot_trading.candle_sync import BROKER, LIMITS, closed_rates
from semi_bot_trading.market_analyst import journal as j
from semi_bot_trading.market_analyst import runner, schedule, tracker, worker


def main():
    if j.ENV != "LIVE":
        raise SystemExit("Run from LIVE only")
    now = dt.datetime.now(dt.UTC)
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    out = j.ROOT / "var/phase84" / now.strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True)
    print(out)

    def ro(p):
        db = sqlite3.connect(p.as_uri() + "?mode=ro", uri=True)
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        return db

    def save(name, rows):
        with (out / name).open("w", encoding="utf8", newline="") as f:
            csv.writer(f).writerows(rows)

    dev = Path(__file__).resolve().parents[1] / "var"
    if dev == j.ROOT / "var":
        raise RuntimeError("Use the offline audit script from the DEV checkout")
    copy_checked(j.DB, out / "restore.sqlite3")
    with (
        closing(ro(dev / "phase83-before/market-analyst-dev.sqlite3")) as old,
        closing(ro(out / "restore.sqlite3")) as db,
        closing(ro(j.FEED)) as feed,
    ):
        check = {}
        for table in [
            "briefings",
            "snapshots",
            "evidence",
            "scenario_events",
            "analyst_views",
            "analyst_calls",
        ]:
            original = set(map(tuple, old.execute("select * from " + table)))
            check[table] = [
                len(original),
                len(original - set(map(tuple, db.execute("select * from " + table)))),
            ]
        original = set(
            map(
                tuple,
                old.execute("select id,briefing_id,parent,root,version from scenarios"),
            )
        )
        check["scenarios"] = [
            len(original),
            len(
                original
                - set(
                    map(
                        tuple,
                        db.execute(
                            "select id,briefing_id,parent,root,version from scenarios"
                        ),
                    )
                )
            ),
        ]
        files = {
            p.relative_to(dev / runner.OUT.name): hashlib.sha256(
                p.read_bytes()
            ).digest()
            for p in (dev / runner.OUT.name).rglob("*")
            if p.is_file()
            and (
                p.name == "dev-preview.json"
                or p.relative_to(dev / runner.OUT.name).parts[0] <= "2026-12-15-02"
            )
        }
        check["files"] = [
            len(files),
            sum(
                not (runner.OUT / p).exists()
                or hashlib.sha256((runner.OUT / p).read_bytes()).digest() != h
                for p, h in files.items()
            ),
        ]
        print(check)
        (out / "migration.json").write_text(json.dumps(check))
        sessions = list(
            db.execute(
                """select slot,due,state,attempts,reason,r.started,r.as_of,b.published,r.source,json_extract(s.data,'$.environment') env,r.id,r.artifact,r.error from analyst_slots a left join runs r on a.run_id=r.id left join briefings b on b.id=r.id left join snapshots s on s.run_id=r.id order by due desc"""
            )
        )
        save("sessions.csv", [sessions[0].keys(), *sessions])
        print(tuple(sessions[0]))
        for session in sessions:
            if session["slot"].startswith("LIVE/") and session["state"] == "published":
                artifact = json.loads(
                    (runner.OUT / session["artifact"] / "approved.json").read_text(
                        "utf8"
                    )
                )
                stored = json.loads(
                    db.execute(
                        "SELECT data FROM briefings WHERE id=?", (session["id"],)
                    ).fetchone()[0]
                )
                assert (
                    artifact["briefing"] == stored
                    and session["source"] == "mt5:XAUUSDm"
                    and session["env"] == "LIVE"
                )
                cutoff = dt.datetime.fromisoformat(session["as_of"])
                started = dt.datetime.fromisoformat(session["started"])
                assert schedule.fresh(feed, started) == cutoff
                rebuilt = worker.build_snapshot(
                    feed, cutoff, source=schedule.SOURCE, environment="LIVE"
                )
                assert rebuilt["data_hash"] == artifact["snapshot_hash"]
                delay = dt.datetime.fromisoformat(
                    session["published"]
                ) - dt.datetime.fromisoformat(session["due"])
                print(session["slot"], session["attempts"], session["published"], delay)
        zones = []
        for row in db.execute(
            "select r.id,s.data,b.data from runs r join snapshots s on s.run_id=r.id join briefings b on r.id=b.id where r.mode='current'"
        ):
            snap, b = map(json.loads, row[1:])
            for tf, frame in snap["frames"].items():
                for c in frame["candles"]:
                    assert c["close_time"] <= snap["as_of_utc"]
                    v = feed.execute(
                        "select open, high,low,close,volume from candles where symbol='XAUUSD' and source='mt5:XAUUSDm' and timeframe=? and open_time=?",
                        (tf, c["open_time"]),
                    ).fetchone()
                    assert v and all(v[k] == c[k] for k in dict(v)), (tf, c)
            for z in b["zones"]:
                zones.append(
                    [
                        row[0],
                        z["display_id"],
                        z["low"],
                        z["high"],
                        z["id"] in b["priority_zone_ids"],
                        *[b["evidence"][k] for k in z["evidence_ids"]],
                    ]
                )
        save("zones.csv", zones)
        print("zones", len(zones))
        save(
            "scenarios.csv",
            db.execute("select * from scenario_events order by scenario_id,at"),
        )

    assert mt.initialize(
        r"C:\Program Files\MetaTrader 5 EXNESS\terminal64.exe", timeout=15000
    )
    try:
        rows = []
        with closing(ro(j.FEED)) as db:
            for tf in LIMITS:
                rates = closed_rates(
                    mt.copy_rates_from_pos(
                        BROKER, getattr(mt, "TIMEFRAME_" + tf), 0, 110
                    ),
                    tf,
                    now,
                )
                matches = 0
                for c in rates[-100:]:
                    v = db.execute(
                        "select close_time,open,high,low,close,volume from candles where source='mt5:XAUUSDm' and symbol='XAUUSD' and timeframe=? and open_time=?",
                        (tf, c.open_time.isoformat()),
                    ).fetchone()
                    diff = (
                        [
                            k
                            for k in dict(v)
                            if v[k]
                            != (
                                c.close_time.isoformat()
                                if k == "close_time"
                                else getattr(c, k)
                            )
                        ]
                        if v
                        else ["missing"]
                    )
                    rows.append([tf, c.open_time.isoformat(), ",".join(diff)])
                    matches += not diff
                print(tf, matches)
        save("candles.csv", rows)
    finally:
        mt.shutdown()

    app = FastAPI()
    analyst_reader.install(app, lambda: "audit", out / "restore.sqlite3")
    checks = []
    with TestClient(app) as client, closing(ro(out / "restore.sqlite3")) as db:
        for (rid,) in db.execute("select id from briefings"):
            assert client.get("/api/market-analyst/briefings/" + rid).status_code == 200
        for rid, s, b in db.execute(
            "select r.id,s.data,b.data from runs r join snapshots s on s.run_id=r.id join briefings b on r.id=b.id where r.mode='current'"
        ):
            snap, report = json.loads(s), json.loads(b)
            for label in report["evidence"].values():
                name, _, time = label.partition(" · ")
                tf = name.split()[0]
                if tf in ("H1", "H4", "D1", "M15") and " = " in name:
                    field, value = name.split(" = ")
                    frame = snap["frames"][tf]
                    candles = frame["candles"]
                    if "Swing" in field:
                        target = next(c for c in candles if c["open_time"] == time)
                        expected = target[
                            "high" if field.endswith(("B", "high")) else "low"
                        ]
                    elif any(x in field for x in ("Fibo hồi", "ATR", "Extension")):
                        a, b = frame["zigzag"][-2:]
                        for anchor in (a, b):
                            assert anchor["confirmed_at"] <= snap["as_of_utc"]
                            assert (
                                next(
                                    c
                                    for c in candles
                                    if c["open_time"] == anchor["time"]
                                )[anchor["side"]]
                                == anchor["price"]
                            )
                        x, y = a["price"], b["price"]
                        if "Fibo hồi" in field:
                            expected = y + float(field.split()[-1]) * (x - y)
                        else:
                            direction = 1 if " B" in field else -1
                            pivot = max(x, y) if direction > 0 else min(x, y)
                            atr = statistics.mean(
                                max(c["high"], p["close"]) - min(c["low"], p["close"])
                                for p, c in zip(candles[-15:-1], candles[-14:])
                            )
                            offset = (
                                atr * float(field.split()[-2])
                                if "ATR" in field
                                else abs(x - y) * (float(field.split()[2]) - 1)
                            )
                            expected = pivot + direction * offset
                    else:
                        continue
                    checks.append(
                        (
                            rid,
                            field,
                            float(value),
                            round(expected, 6),
                            abs(float(value) - expected) < 0.000501,
                        )
                    )
                if name.startswith("Impulse "):
                    tf = name.split()[1]
                    bars = snap["frames"][tf]["candles"]
                    idx = next(i for i, c in enumerate(bars) if c["open_time"] == time)
                    c = bars[idx]
                    nums = list(
                        map(float, re.findall(r"\d+\.?\d*", name.split("mở ")[1]))
                    )
                    body = abs(c["open"] - c["close"])
                    ratio = body / statistics.median(
                        abs(k["open"] - k["close"]) for k in bars[idx - 20 : idx]
                    )
                    checks.append(
                        (
                            rid,
                            name,
                            nums[3],
                            ratio,
                            nums[:2] == [c["open"], c["close"]]
                            and abs(nums[2] - body) < 0.00051
                            and abs(nums[3] - ratio) < 0.0051,
                        )
                    )
    print("evidence", len(checks), "mismatch", [r[1:] for r in checks if not r[-1]][:5])
    save("checks.csv", checks)
    scratch = out / "tracker.sqlite3"
    shutil.copyfile(out / "restore.sqlite3", scratch)
    with j.connect(scratch, write=True) as db, closing(ro(j.FEED)) as feed:
        ids = "select s.id from scenarios s join runs r on r.id=s.briefing_id where r.mode='current'"

        def state():
            return [
                list(map(tuple, db.execute(q)))
                for q in [
                    f"select id,state,checkpoint,gap from scenarios where id in ({ids}) order by id",
                    f"select * from scenario_events where scenario_id in ({ids}) order by scenario_id,at,kind",
                    f"select * from analyst_excursions where scenario_id in ({ids}) order by scenario_id",
                ]
            ]

        original = state()
        db.execute(
            f"delete from scenario_events where scenario_id in ({ids}) and kind!='waiting'"
        )
        db.execute(f"delete from analyst_excursions where scenario_id in ({ids})")
        db.execute(
            f"update scenarios set state='waiting',gap=0,checkpoint=(select published from briefings where id=briefing_id) where id in ({ids})"
        )
        tracker.track(db, feed, until=now)
        first = state()
        tracker.track(db, feed, until=now)
        assert first == state()
        diffs = [len(set(x) ^ set(y)) for x, y in zip(first, original)]
        print("rebuild diffs", diffs)
        save("rebuilt.csv", first[1])

    if (
        len(files) != 36
        or any(v[1] for v in check.values())
        or any(not row[-1] for row in checks)
        or any(diffs)
        or len(rows) != 600
        or any(row[-1] for row in rows)
    ):
        raise SystemExit("Review mismatches in the audit output")


if __name__ == "__main__":
    main()
