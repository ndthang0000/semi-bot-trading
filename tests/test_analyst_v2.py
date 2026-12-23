import json
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

from semi_bot_trading.market_analyst import controls, runner
from semi_bot_trading.market_analyst import journal as j
from semi_bot_trading.market_analyst import operations as ops
from semi_bot_trading.market_analyst import skill_v2 as v
from tests.test_market_analyst_runner import answer, packet


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.data = packet()
        self.data.update(
            contract="v2",
            events={},
            coverage="none",
            facts={"E2": {"kind": "swing", "group": "L"}},
        )
        self.data["zones"]["Z1"]["counter"] = ["E1"]
        self.a = answer()
        self.a.update(
            summary_refs=["E2"],
            recap=[],
            zone_notes=[
                dict(
                    zone="Z1",
                    basis=["E2"],
                    challenge="E1",
                    why="Gần đáy",
                    weakness="Đà giảm mạnh",
                )
            ],
        )
        self.a["scenarios"][0]["watch"] = "Quan sát rút chân"

    def verify(self):
        return v.verify(json.dumps(self.a), self.data, datetime.now(UTC))

    def test_roundtrip(self):
        b, a = self.verify()
        review = v.review(dict(analysis=a.model_dump(), packet=self.data))
        self.assertEqual(review["notes"]["Z1"]["basis"], ["Đáy"])
        self.assertEqual(b.scenarios[0].confirm.tf, "M15")
        self.assertIsNone(v.review(dict(analysis={}, packet={})))

    def test_abstain(self):
        self.a["scenarios"] = []
        self.assertFalse(self.verify()[0].scenarios)

    def test_invalid_prose(self):
        for x in [
            "Giá 3000",
            "POC",
            "D1",
            "H4",
            "<b>",
            "Fed",
            "vào lệnh",
            "E22",
            "**giá**",
            "mua",
            "giá ３４",
            "https://host",
        ]:
            with self.subTest(x=x), self.assertRaises(ValueError):
                self.a["zone_notes"][0]["why"] = x
                self.verify()

    def test_scope(self):
        for k, x in [
            ("zone", "Z2"),
            ("challenge", "E2"),
            ("basis", ["E1"]),
            ("basis", ["E2", "E2"]),
        ]:
            with self.subTest(k=k), self.assertRaises(ValueError):
                self.setUp()
                self.a["zone_notes"][0][k] = x
                self.verify()

    def test_future_or_reversed_events(self):
        self.data["events"] = {"R1": {}, "R2": {}}
        for keys in [[], ["R3"], ["R2", "R1"]]:
            self.a["recap"] = keys
            with self.assertRaises(ValueError):
                self.verify()

    def test_modules_and_ceiling(self):
        d, p, h = v.compile_prompt(self.data, runner.SKILL, 56000)
        self.assertFalse(any("volume" in name for name in d["modules"]))
        self.assertIn("09-thesis-review.md", d["modules"])
        with self.assertRaises(ValueError):
            v.compile_prompt(d, runner.SKILL, 20)

    def test_future_candle(self):
        snap = dict(
            as_of_utc=self.data["as_of"],
            frames={
                "M15": dict(candles=[dict(close_time="2026-01-01T01:00:00+00:00")])
            },
        )
        with self.assertRaisesRegex(ValueError, "future candle"):
            v.enrich(self.data, snap, {})

    def test_pivot_confirmed_too_late(self):
        self.data["legs"] = {
            "H1": dict(anchors=[dict(confirmed_at="2026-01-01T01:00:00+00:00")])
        }
        with self.assertRaisesRegex(ValueError, "future pivot"):
            v.enrich(self.data, dict(as_of_utc=self.data["as_of"], frames={}), {})


class OpsTests(unittest.TestCase):
    def test_local_critical_and_recovery(self):
        with j.connect(Path(":memory:"), write=True) as db:
            db.execute(
                "INSERT INTO analyst_scores VALUES('u','id','x','[]',5,1,'','2026')"
            )
            for _ in range(2):
                ops.migrate(db)
            self.assertTrue(controls.halted(db))
            self.assertEqual(
                db.execute("select count(*) from analyst_incidents").fetchone()[0], 1
            )
            ops.resolve(db, db.execute("SELECT id FROM analyst_incidents").fetchone()[0], "Verified historical source")
            self.assertFalse(controls.halted(db))
            key = ops.open_incident(db, "test", "data")
            self.assertTrue(controls.halted(db))
            ops.resolve(db, key, "Validated corrected source")
            self.assertFalse(controls.halted(db))
            self.assertEqual(
                db.execute("select critical from analyst_scores").fetchone()[0], 1
            )

    def test_pin(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            j.connect(Path(":memory:"), write=True) as db,
        ):
            flag = Path(folder) / "flags.json"
            flag.write_text('{"analyst_version":"v2","v2_slot":"a"}')
            with patch.object(ops, "SWITCHES", flag), patch.object(j, "ENV", "LIVE"):
                for rid in ("a", "b", "retry"):
                    db.execute("INSERT INTO runs(id) VALUES(?)", (rid,))
                self.assertEqual(ops.pin(db, "a", "a")["variant"], "v2")
                db.execute("INSERT INTO analyst_slots(slot) VALUES('a')")
                db.execute("INSERT INTO analyst_attempts VALUES('a','a')")
                flag.write_text("{}")
                self.assertEqual(ops.pin(db, "retry", "a")["variant"], "v2")
                self.assertEqual(ops.pin(db, "b", "b")["variant"], "v1")

    def test_all_live_slots_still_require_explicit_opt_in(self):
        with tempfile.TemporaryDirectory() as tmp, j.connect(Path(":memory:"), write=True) as db:
            flag = Path(tmp) / "flags.json"
            with patch.object(ops, "SWITCHES", flag), patch.object(j, "ENV", "LIVE"):
                for rid, scope, slot, expected in (
                    ("a", None, "asia", "v1"),
                    ("b", "london", "asia", "v1"),
                    ("c", "*", None, "v1"),
                    ("d", "*", "asia", "v2"),
                    ("e", "*", "london", "v2"),
                    ("f", "*", "new_york", "v2"),
                ):
                    flag.write_text(json.dumps(dict(analyst_version="v2", v2_slot=scope)))
                    db.execute("INSERT INTO runs(id) VALUES(?)", (rid,))
                    self.assertEqual(ops.pin(db, rid, slot)["variant"], expected)

    def test_versions(self):
        v1 = ops.manifest("v1")
        v2 = ops.manifest("v2")
        self.assertNotEqual(v1["versions"]["comparison"], v2["versions"]["comparison"])
        self.assertEqual(v1["versions"]["data_version"], v2["versions"]["data_version"])
        classified = {p for paths in v2["files"].values() for p in paths}
        for p in (ops.ROOT / "semi_bot_trading/market_analyst").glob("*.py"):
            if p.name != "__init__.py":
                self.assertIn(p.relative_to(ops.ROOT).as_posix(), classified)
