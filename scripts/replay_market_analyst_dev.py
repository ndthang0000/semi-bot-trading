"""Replay the frozen DEV set locally without launching Codex or touching the holdout."""
import argparse
import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

from scripts.market_analyst_cases import DOC, load, snapshot as chart
from semi_bot_trading.market_analyst.render import markdown
from semi_bot_trading.market_analyst.runner import OUT, prepare
from semi_bot_trading.market_analyst.snapshot import ROOT, build_snapshot, parse
from semi_bot_trading.market_analyst.validation import validate
from semi_bot_trading.market_analyst import journal, tracker


def require(condition, message):
    if not condition:
        raise ValueError(message)


def trace(report, source, feed, sequential):
    # Independent in-memory journal per choice, including reports with no selections.
    with journal.connect(Path(":memory:"), write=True) as db:
        job = journal.enqueue(db, source, report.as_of_utc)
        journal.claim(db)
        journal.publish(db, job["id"], dict(source=source, briefing=report.model_dump()))
        for s in report.scenarios:
            if sequential:
                t = report.as_of_utc
                while t < s.expires_at_utc:
                    t += timedelta(minutes=15)
                    tracker.track(db, feed, t)
            tracker.track(db, feed, s.expires_at_utc)
        return [dict(r) for r in db.execute("SELECT * FROM scenario_events ORDER BY rowid")]


def simulate(data, now, feed, traces):
    """Exercise every choice, not just the top three. Use synthetic prose only."""
    answer = dict(summary="Kiểm thử", change="Kiểm thử", bull="Tăng", bear="Giảm",
                  wait_for="Chờ", reconsider_if="Đổi hướng")
    ids = set()
    for key, opt in list(data["choices"].items()) or [(None, None)]:
        answer["scenarios"] = [] if not opt else [dict(
            choice=key, support=opt["support"][0], counter=opt["counter"][0],
            thesis="Giả thuyết", counterargument="Phản biện")]
        report, _ = validate(json.dumps(answer), data, now)
        text = markdown(dict(briefing=report.model_dump(), source=data["source"], packet=data, analysis=answer))
        require(bool(text), "no Markdown")
        events = trace(report, data["source"], feed, False)
        require(events == trace(report, data["source"], feed, True), "tracker replay mismatch")
        traces.extend(events)
        for scenario in report.scenarios:
            require(scenario.id not in ids and scenario.display_id == key, "duplicate scenario")
            ids.add(scenario.id)
    return ids


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--legacy-archive", type=Path, help="Pre-migration Cent database for historical audits")
    args = parser.parse_args()
    path = args.legacy_archive or ROOT / "var/trading.sqlite3"
    source = "mt5:XAUUSDc" if args.legacy_archive else "mt5:XAUUSDm"
    cases = [c for c in json.loads((DOC / "cases.json").read_text()) if c["split"] == "dev"]
    require([c["id"] for c in cases] == [f"X{i:02}" for i in range(1, 17)], "unexpected DEV manifest")
    hourly, intraday = load("H1"), load("M15")
    results, ids = [], set()
    now = datetime.now(UTC)
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        for case in cases:
            snap = build_snapshot(db, parse(case["as_of_utc"]), source=source)
            expected = chart(case, hourly, intraday)
            matches = True
            for tf in ("H1", "M15"):
                rows = snap["frames"][tf]["candles"]
                actual = [[r[k] for k in ("open_time", "open", "high", "low", "close")] for r in rows[-48:]]
                matches = matches and actual == expected[tf]
                require([r[0] for r in actual] == [r[0] for r in expected[tf]], "timestamp drift")
                require(not args.legacy_archive or actual == expected[tf], f"{case['id']} {tf} OHLC changed")
            data, payload, _ = prepare(snap, OUT)
            require(prepare(snap, OUT)[1] == payload, "unstable input")
            traces = []
            current = simulate(data, now, db, traces)
            require(not ids.intersection(current), "scenario collision across reports")
            ids.update(current)
            results.append(dict(case=case["id"], status=snap["data_status"], cutoff=data["as_of"],
                                missing=data["missing"], choices=len(current), zones=len(data["zones"]),
                                hash=snap["data_hash"], source=source, chart_match=matches, tracker_match=True,
                                events=traces))
    cached = []
    for path in sorted(OUT.glob("*/approved.json")):
        try:
            item = json.loads(path.read_text(encoding="utf8"))
            raw = json.dumps(item["analysis"], ensure_ascii=False)
            report, _ = validate(raw, item["packet"], now)
            markdown(dict(item, briefing=report.model_dump()))
            cached.append(dict(run=path.parent.name, accepted=True))
        except (ValueError, KeyError, TypeError, OSError) as exc:
            cached.append(dict(run=path.parent.name, accepted=False, error=type(exc).__name__))
    target = ROOT / ("var/market-analyst-phase5.json" if args.legacy_archive else "var/market-analyst-phase81.json")
    target.write_text(json.dumps(dict(mode="offline", cases=results, distinct_scenarios=len(ids),
                                      cached_responses=cached), indent=2), encoding="utf8")
    print(target, len(results), len(ids), cached)


if __name__ == "__main__":
    main()
