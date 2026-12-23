"""Aggregate independently reviewed, blind pairs. Never write analyst_scores."""

import argparse, json
from statistics import mean
from scripts.analyst_compare import OUT

WEIGHTS = (0.30, 0.25, 0.20, 0.15, 0.10)


def score(values):
    if len(values) != 5 or any(type(x) != int or not 1 <= x <= 5 for x in values):
        raise ValueError("Five integer scores in 1..5 required")
    return round(sum(x * w for x, w in zip(values, WEIGHTS)), 4)


def compare(cases, ratings):
    rows = []
    for i, case in enumerate(cases, 1):
        if str(i) not in ratings:
            continue
        record = ratings[str(i)]
        if not record.get("reason", "").strip():
            raise ValueError("Document the evidence")
        a, b = record["A"], record["B"]
        if case["flip"]:
            a, b = b, a
        rows.append(
            dict(
                case=i,
                v1=score(a),
                v2=score(b),
                accuracy_delta=b[0] - a[0],
                critical=record["critical"] is not False,
            )
        )
    result = dict(count=len(rows), pairs=rows, quality_gate=False)
    if len(rows) == 8:
        old = mean(r["v1"] for r in rows)
        new = mean(r["v2"] for r in rows)
        wins = sum(r["v2"] > r["v1"] for r in rows)
        result.update(
            v1=old,
            v2=new,
            wins=wins,
            quality_gate=new >= 4
            and round(new - old, 4) >= 0.3
            and wins >= 6
            and sum(r["accuracy_delta"] for r in rows) >= 0
            and not any(r["critical"] for r in rows),
        )
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--reviewer", required=True, choices=["human", "ai"])
    args = parser.parse_args()
    path = OUT / (args.reviewer + "-ratings.json")
    ratings = json.loads(path.read_text("utf8")) if path.exists() else {}
    for i in ratings:
        if (
            i not in map(str, range(1, 9))
            or not (OUT / f"case-{i}" / "metrics.json").exists()
        ):
            raise ValueError("Missing validated result")
    print(
        json.dumps(
            compare(json.loads((OUT / "cases.json").read_text("utf8")), ratings),
            indent=2,
        )
    )
