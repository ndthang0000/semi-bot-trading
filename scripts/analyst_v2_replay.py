"""Run v2 contract and all deterministic choices over DEV X01–16 without model calls."""

import json
from contextlib import closing
from datetime import UTC, datetime

from scripts.market_analyst_cases import DOC
from scripts.replay_market_analyst_dev import trace
from semi_bot_trading.market_analyst import journal as j
from semi_bot_trading.market_analyst import runner, worker
from semi_bot_trading.market_analyst import skill_v2 as v
from semi_bot_trading.market_analyst.snapshot import build_snapshot, parse


def main():
    if j.ENV != "DEV":
        raise SystemExit("DEV only")
    cases = [
        c for c in json.loads((DOC / "cases.json").read_text()) if c["split"] == "dev"
    ]
    assert [c["id"] for c in cases] == [f"X{i:02}" for i in range(1, 17)]
    results = []
    with closing(worker.feed()) as feed:
        for c in cases:
            snap = build_snapshot(feed, parse(c["as_of_utc"]), source="mt5:XAUUSDm")
            d, payload, _ = runner.prepare(snap, runner.OUT, variant="v2")
            baseline = runner.prepare(snap, runner.OUT)[0]
            assert d["choices"] == baseline["choices"]
            assert {k: z["zone_id"] for k, z in d["zones"].items()} == {
                k: z["zone_id"] for k, z in baseline["zones"].items()
            }
            assert payload == runner.prepare(snap, runner.OUT, variant="v2")[1]
            for choice, opt in d["choices"].items():
                zone = d["zones"][opt["zone"]]
                support = zone["support"][0]
                counter = next(
                    k
                    for k in d["evidence"]
                    if k == "M15" or k == "H1" or k.startswith("leg_")
                )
                synthetic = dict(
                    summary="Kiểm thử",
                    summary_refs=[support],
                    recap=list(d["events"])[:2],
                    change="So sánh",
                    bull="Tăng",
                    bear="Giảm",
                    wait_for="Chờ",
                    reconsider_if="Xem lại",
                    zone_notes=[
                        dict(
                            zone=opt["zone"],
                            basis=[support],
                            challenge=counter,
                            why="Cấu trúc",
                            weakness="Động lượng",
                        )
                    ],
                    scenarios=[
                        dict(
                            choice=choice,
                            support=opt["support"][0],
                            counter=opt["counter"][0],
                            thesis="Giả thuyết",
                            counterargument="Phản biện",
                            watch="Diễn biến",
                        )
                    ],
                )
                b, a = v.verify(json.dumps(synthetic), d, datetime.now(UTC))
                assert trace(b, d["source"], feed, True) == trace(
                    b, d["source"], feed, False
                )
            results.append(
                dict(case=c["id"], choices=len(d["choices"]), size=len(payload))
            )
    target = j.ROOT / "var/phase95"
    target.mkdir(exist_ok=True)
    runner.write(target / "X16.json", results)
    print(
        len(results),
        sum(r["choices"] for r in results),
        max(r["size"] for r in results),
    )


if __name__ == "__main__":
    main()
