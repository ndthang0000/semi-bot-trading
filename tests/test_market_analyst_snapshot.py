import json
import sqlite3
import unittest
from datetime import datetime, timedelta

from semi_bot_trading.market_analyst.snapshot import (
    HOUR, STEP, aggregate_h4, build_snapshot, parse, references, structure, trading_time,
)

END = parse("2026-12-10T14:00:00+00:00")


def bars(tf, count, end=END):
    return [dict(open_time=(end - i * STEP[tf]).isoformat(),
                 close_time=(end - (i-1) * STEP[tf]).isoformat(),
                 open=3501, high=3503, low=3500, close=3502, volume=10)
            for i in range(count, 0, -1)]


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.executescript("""
            CREATE TABLE candles(symbol,source,timeframe,open_time,close_time,open,high,low,close,volume);
            CREATE TABLE instrument_metadata(symbol,trade_tick_size,point);
            INSERT INTO instrument_metadata VALUES('XAUUSD',0.001,0.001);
            CREATE TABLE accounts(secret);
            INSERT INTO accounts VALUES('PRIVATE');
        """)
        for tf in ("H1", "M15"):
            self.insert(tf, reversed(bars(tf, 40)))

    def insert(self, tf, rows, source="feed"):
        self.db.executemany("INSERT INTO candles VALUES('XAUUSD',?,?,?,?,?,?,?,?,?)",
                            [(source, tf, *r.values()) for r in rows])

    def snapshot(self, cutoff=END):
        return build_snapshot(self.db, cutoff, source="feed")

    def test_cutoff_isolation_and_short_warmup(self):
        original = self.snapshot()
        self.insert("M15", bars("M15", 4, END + HOUR))
        self.insert("H1", bars("H1", 1, END + HOUR))
        self.insert("D1", bars("D1", 1, END + 10 * HOUR))
        self.insert("M15", bars("M15", 1), "other")
        self.assertEqual(original["data_hash"], self.snapshot()["data_hash"])
        self.assertNotIn("PRIVATE", json.dumps(original))
        self.assertEqual(original["data_status"], "degraded")
        self.assertEqual(original["frames"]["D1"]["count"], 0)
        self.assertIn("current_broker_day", original["missing"])
        frame = original["frames"]["H1"]
        self.assertIsNone(frame["ema"]["samples"][-1]["ema_200"])
        self.assertEqual(frame["atr14"], 3)
        self.assertEqual(frame["gaps"], [])

    def test_daily_overlap_is_feed_specific_and_main_takes_precedence(self):
        daily = bars("D1", 1, END - 14 * HOUR)
        self.insert("D1", daily, "other")
        self.db.execute("CREATE TABLE analyst_candle_overlaps AS SELECT * FROM candles WHERE timeframe='D1'")
        self.db.execute("UPDATE analyst_candle_overlaps SET source='feed', high=3560")
        self.assertEqual(self.snapshot()["levels"]["previous_day"]["high"], 3560)
        self.db.execute("UPDATE candles SET source='feed' WHERE timeframe='D1'")
        self.assertEqual(self.snapshot()["levels"]["previous_day"]["high"], 3503)

    def test_higher_frames_never_bridge_missing_trading_candle(self):
        for tf in ("H4","D1"):
            data = bars(tf,24,END - 14 * HOUR)
            del data[-3]
            self.insert(tf,data)
        snap = self.snapshot()
        for tf in ("H4","D1"):
            self.assertIn(tf+".gaps",snap["missing"])
            self.assertIn(tf,snap["missing"])
            self.assertEqual(snap["frames"][tf]["count"],2)
            self.assertIsNone(snap["frames"][tf]["atr14"])

    def test_duplicate_refused(self):
        self.insert("M15", bars("M15", 1))
        with self.assertRaises(ValueError):
            self.snapshot()

    def test_weekend_gap_continues_into_trading_hours(self):
        self.db.execute("DELETE FROM candles")
        for tf in ("H1", "M15"):
            self.insert(tf, bars(tf, 20, parse("2026-12-04T22:00:00Z")))
            self.insert(tf, bars(tf, 2, END))
        result = self.snapshot()
        self.assertEqual(result["data_status"], "blocked")
        for tf in ("H1", "M15"):
            self.assertIn(tf+".recent_gap", result["blockers"])
            self.assertIn(tf+".gaps", result["missing"])

    def test_missing_previous_day_and_normal_weekend(self):
        wed = parse("2026-12-09T14:00:00Z")
        monday = bars("D1", 1, parse("2026-12-08T00:00:00Z"))
        self.assertIsNone(references(monday, [], wed)["previous_day"])
        friday = bars("D1", 1, parse("2026-12-05T00:00:00Z"))
        self.assertIsNotNone(references(friday, [], parse("2026-12-06T23:30:00Z"))["previous_day"])

    def test_long_outage_cannot_restart_profile(self):
        self.insert("M1", bars("M1", 900))
        self.db.execute("""DELETE FROM candles WHERE timeframe='M1'
                           AND open_time BETWEEN '2026-12-10T03' AND '2026-12-10T04'""")
        p = self.snapshot()["tick_volume_profiles"]["current_broker_day"]
        self.assertEqual(p["reason"], "incomplete_m1")

    def test_stale_and_weekend(self):
        self.assertEqual(self.snapshot(END + STEP["M15"])["blockers"], ["M15"])
        self.assertIn("market_closed", self.snapshot(END + 48 * HOUR)["blockers"])
        self.assertTrue(trading_time(parse("2026-07-05T22:15:00Z")))
        self.assertFalse(trading_time(parse("2026-12-06T22:15:00Z")))
        for date in (datetime(2026, 1, 1), END + timedelta(minutes=3)):
            with self.assertRaises(ValueError):
                self.snapshot(date)

    def test_pivot_needs_confirmation_close(self):
        candles = bars("H1", 9)
        candles[4]["high"] = 3520
        def points(data):
            return structure(data, "XAUUSD", "H1", 4, 0)["zigzag"]
        self.assertFalse(points(candles[:-1]))
        self.assertEqual(points(candles)[0]["confirmed_at"], END.isoformat())

    def test_h4_native_and_incomplete_groups(self):
        hourly = bars("H1", 8, END + 2 * HOUR)
        self.assertEqual(len(aggregate_h4(hourly, 0)), 2)
        self.assertEqual(len(aggregate_h4(hourly[1:], 0)), 1)
        self.assertEqual(len(aggregate_h4(hourly[:2] + hourly[3:], 0)), 1)
        self.insert("D1", bars("D1", 1, END - 14 * HOUR))
        self.insert("H4", bars("H4", 1, END - 2 * HOUR))
        audit = self.snapshot()["h4_audit"]
        self.assertEqual(audit, {"compared": 1, "mismatches": [], "preview_only": []})

    def test_session_dst_and_no_previous_session_bleed(self):
        for month, expected in ((7, 12), (12, 13)):
            end = END.replace(month=month)
            ref = references([], bars("M15", 100, end), end)
            self.assertEqual(parse(ref["new_york"]["start"]).hour, expected)
            early = end - 10 * HOUR
            self.assertIsNone(references([], bars("M15", 100, early), early)["new_york"])

    def test_m1_gap_and_source_isolation(self):
        # Winter rollover is 22:00–23:00 UTC for this feed.
        self.insert("M1", bars("M1", 23 * 60, END - 16 * HOUR))
        current = bars("M1", 15 * 60 - 1)
        self.insert("M1", current)
        self.db.execute("DELETE FROM candles WHERE timeframe='M1' AND open_time=?", (current[40]["open_time"],))
        self.insert("M1", [current[40]], "other")
        result = self.snapshot()["tick_volume_profiles"]
        self.assertEqual(result["current_broker_day"]["reason"], "incomplete_m1")
        self.insert("M1", [current[40]])
        result = self.snapshot()["tick_volume_profiles"]
        self.assertEqual(result["current_broker_day"]["status"], "ready")
        self.assertEqual(result["current_broker_day"]["opening_delay_minutes"], 1)
        self.assertEqual(result["current_broker_day"]["range_start"], current[0]["open_time"])
        self.assertEqual(result["previous_broker_day"]["status"], "ready")
