import unittest
from datetime import UTC, datetime, timedelta

from semi_bot_trading.market_analyst.zones import (
    build_map, clusters, lifecycle, markdown, quantize, rank, seeds, settings,
)

BASE = datetime(2026, 6, 1, tzinfo=UTC)


def at(i):
    return (BASE + timedelta(hours=i)).isoformat()


def leg(up=True):
    prices = [3300, 3380] if up else [3380, 3300]
    zz = [dict(time=at(i), confirmed_at=at(i+4), price=p, side="high" if p == 3380 else "low",
               label="HH" if p == 3380 else "LL") for i, p in zip((5, 15), prices)]
    bars = [dict(open_time=at(i), close_time=at(i+1), open=3350, close=3351, high=3352, low=3349)
            for i in range(30)]
    return dict(zigzag=zz, atr14=10, last_close=at(30), swings=zz, candles=bars)


def snapshot():
    return dict(symbol="XAUUSD", source="mock", data_hash="test", as_of_utc=at(30),
                missing=["D1", "H4"], blockers=[], data_status="degraded", tick_size=0.01,
                levels={}, frames={"H1": leg(), "M15": leg()})


class ZoneTests(unittest.TestCase):
    def setUp(self):
        self.cfg = settings()
        self.points = seeds(leg(), "H1", self.cfg, 0.01)

    def test_both_directions_and_outside_levels(self):
        for up in (True, False):
            points = seeds(leg(up), "H1", self.cfg, 0.01)
            def prices(kind):
                return [e["low"] for e in points if e["kind"] == kind]
            self.assertEqual(prices("offset"), [3390, 3400, 3290, 3280])
            self.assertEqual(prices("extension"), [3401.76, 3429.44, 3278.24, 3250.56])
            self.assertEqual(prices("retracement"), [3349.44, 3340, 3330.56][::1 if up else -1])
        self.assertEqual(quantize(3278.245, 0.01), 3278.25)

    def test_missing_or_ambiguous_anchors(self):
        for frame in (leg() | {"zigzag": []}, leg() | {"atr14": 100}, leg() | {"atr14": None}):
            self.assertFalse(seeds(frame, "H1", self.cfg, 0.01))
        frame = leg()
        frame["zigzag"][0]["time"] = at(15)
        self.assertFalse(seeds(frame, "H1", self.cfg, 0.01))

    def test_merge_role_cap_and_shared_origin(self):
        e = self.points[-1]
        f = dict(e, low=e["low"]+1, high=e["high"]+1, id="second")
        g = dict(f, role="resistance", id="third")
        self.assertEqual(len(clusters([e, f, g], 1, 2.5, 0.01)), 3)
        result = clusters([e, f, g], 1, 4, 0.01)
        self.assertEqual(len(result), 2)
        merged = next(x for x in result if x["role"] == "support")
        zone = rank(merged, [g], [], 10, 3333, "neutral", self.cfg)
        self.assertEqual(zone["components"]["confluence"], 0)
        self.assertEqual(zone["opposing_ids"], ["third"])
        self.assertLess(zone["components"]["conflict"], 0)
        self.assertEqual(rank(merged, [], [], 10, 3300, "neutral", self.cfg)["state"], "wrong_side")

    def test_touch_runs_and_break(self):
        bars = leg()["candles"][:7]
        bars[3].update(low=3354, high=3356, close=3355)
        bars[5].update(low=3340, close=3341)
        self.assertEqual(lifecycle(bars, at(1), "support", 3348, 3350), ([at(1), at(4)], at(6)))
        self.assertEqual(lifecycle(bars, at(1), "resistance", 3348, 3354)[1], at(4))

    def test_blocked_and_no_leg(self):
        data = snapshot()
        self.assertFalse(build_map(data | {"data_status": "blocked"})["zones"])
        data["frames"]["H1"]["zigzag"] = []
        data["levels"]["asia"] = dict(start=at(0), end=at(30), high=3352, low=3349)
        self.assertFalse(build_map(data)["zones"])

    def test_future_data_rejected(self):
        data = snapshot()
        data["frames"]["H1"]["zigzag"][-1]["confirmed_at"] = at(31)
        with self.assertRaises(ValueError):
            build_map(data)

    def test_deterministic_and_traceable(self):
        report = build_map(snapshot())
        self.assertEqual(report, build_map(snapshot()))
        self.assertIn("3401.76", markdown(report))
        self.assertTrue(report["priority_ids"])
        self.assertLessEqual(len(report["priority_ids"]), 3)
        self.assertLessEqual(len(report["zones"]), 8)
        for z in report["zones"]:
            self.assertTrue(set(z["seed_ids"]) <= report["evidence"].keys())
            self.assertEqual(z["score"], round(sum(z["components"].values()), 2))
            if z["state"] == "far":
                self.assertNotIn(z["id"], report["priority_ids"])
