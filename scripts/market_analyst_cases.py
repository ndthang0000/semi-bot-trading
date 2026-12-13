"""Offline DEV exercise. No MT5, network, AI or trading database access."""
import argparse
import csv
import json
from datetime import datetime, timedelta
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs/market-analyst"
OUT = ROOT / "var/market-analyst-review"
KINDS = ("up", "down", "range", "sweep", "failed_break", "volatile")
HOUR = timedelta(hours=1)


def load(tf):
    with (DOC / f"bars_{tf}.csv").open() as f:
        return {datetime.fromisoformat(r["time"]): tuple(float(r[k]) for k in ("open", "high", "low", "close"))
                for r in csv.DictReader(f)}


def classify(bars):
    base, prev, last = bars[-22:-2], bars[-2], bars[-1]
    hi, lo = max(b[1] for b in base), min(b[2] for b in base)
    typical = median(b[1] - b[2] for b in base)
    if last[1] - last[2] >= typical * 2.5:
        return "volatile"
    if (prev[3] > hi or prev[3] < lo) and lo < last[3] < hi:
        return "failed_break"
    if lo < prev[3] < hi and lo < last[3] < hi and (last[1] > hi or last[2] < lo):
        return "sweep"
    displacement = last[3] - base[0][0]
    if abs(displacement) >= typical * 4:
        return "up" if displacement > 0 else "down"
    if hi - lo <= typical * 5 and abs(displacement) < typical and lo <= last[3] <= hi:
        return "range"


def select(h1, m15):
    # One cutoff per weekly window, never using a later candle to label it.
    cases = []
    for i in range(24):
        start = datetime.fromisoformat("2026-06-22T00:00:00+00:00") + timedelta(days=7*i)
        kind = KINDS[(0, 2, 1, 3, 4, 5)[i % 6]]
        for t in sorted(k for k in m15 if start <= k < start + timedelta(days=7) and 6 <= k.hour < 19):
            end = t + HOUR / 4
            h_end = end.replace(minute=0)
            mt = [end - j * HOUR / 4 for j in range(48, 0, -1)]
            ht = [h_end - j * HOUR for j in range(48, 0, -1)]
            # H1 trading sessions have daily breaks. Take the last 48 available bars.
            if not all(k in m15 for k in mt) or ht[-1] not in h1:
                continue
            if min(m15[k][2] for k in mt) <= 3000 or classify([m15[k] for k in mt]) != kind:
                continue
            closed = sorted(k for k in h1 if k + HOUR <= end)[-48:]
            if len(closed) < 48 or min(h1[k][2] for k in closed) <= 3000 or any(b - a > 4 * HOUR for a, b in zip(closed, closed[1:])):
                continue
            cases.append(dict(id=f"X{i+1:02}", split="dev" if i < 16 else "holdout",
                              as_of_utc=end.isoformat(), kind=kind,
                              review_end_utc=(end + 24 * HOUR).isoformat()))
            break
        else:
            raise ValueError(f"no {kind} from {start}")
    return cases


def snapshot(case, h1, m15):
    end = datetime.fromisoformat(case["as_of_utc"])
    result = {"id": case["id"], "cutoff": case["as_of_utc"]}
    for tf, data, step in [("H1", h1, HOUR), ("M15", m15, HOUR / 4)]:
        keys = sorted(k for k in data if k + step <= end)[-48:]
        if len(keys) != 48 or end - keys[-1] >= 2 * step:
            raise ValueError(f"incomplete {tf} for {case['id']}")
        if min(data[k][2] for k in keys) <= 3000:
            raise ValueError("chart must stay above 3000")
        result[tf] = [[k.isoformat(), *data[k]] for k in keys]
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--holdout", action="store_true", help="Only after freezing the method")
    parser.add_argument("--select", action="store_true", help="Print proposed manifest for audit")
    args = parser.parse_args()
    h1, m15 = load("H1"), load("M15")
    if args.select:
        print(json.dumps(select(h1, m15), indent=2))
        return
    split = "holdout" if args.holdout else "dev"
    manifest = json.loads((DOC / "cases.json").read_text(encoding="utf8"))
    charts = [snapshot(c, h1, m15) for c in manifest if c["split"] == split]
    OUT.mkdir(parents=True, exist_ok=True)
    page = (DOC / "review.html").read_text(encoding="utf8")
    target = OUT / f"{split}-2026.html"
    target.write_text(page.replace("/*CASES*/[]", json.dumps(charts)), encoding="utf8")
    print(target, len(charts))


if __name__ == "__main__":
    main()
