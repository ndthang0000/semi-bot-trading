import sqlite3
import unittest
from datetime import UTC, datetime, timedelta

from semi_bot_trading.candle_sync import closed_rates, count_needed, save, sync_frame, finalize


class CandleSyncTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.execute("""CREATE TABLE candles(id PRIMARY KEY,symbol,timeframe,open_time,
            close_time,open,high,low,close,volume,source, UNIQUE(symbol,timeframe,open_time))""")
        self.now = datetime(2026, 12, 11, 12, tzinfo=UTC)
        self.rates = [dict(time=(self.now - timedelta(hours=h)).timestamp(),
                           open=4, high=5, low=2, close=3, tick_volume=100) for h in (12, 8, 4, 0)]
        self.bars = closed_rates(self.rates, "H4", self.now)

    def test_closed_only_and_gap_repair(self):
        self.assertEqual(len(self.bars), 3)
        self.assertEqual(count_needed(self.db, "H4", self.now, False), 6000)
        save(self.db, "H4", self.bars[::2])
        self.assertEqual(save(self.db, "H4", self.bars)["added"], 1)
        self.assertEqual(save(self.db, "H4", self.bars)["added"], 0)
        self.assertEqual(count_needed(self.db, "H4", self.now, False), 12)

    def test_preserves_other_feed(self):
        save(self.db, "H4", self.bars)
        with self.db:
            self.db.execute("UPDATE candles SET source='old'")
        self.assertEqual(save(self.db, "H4", self.bars)["separate"], 3)
        self.assertEqual(save(self.db, "H4", self.bars)["separate"], 0)
        self.assertEqual(self.db.execute("SELECT count(*) FROM candles WHERE source='old'").fetchone()[0], 3)

    def test_reject_invalid(self):
        for rows in (self.rates[::-1], self.rates[:1]*2, [dict(self.rates[0], low=6)]):
            with self.assertRaises(ValueError):
                closed_rates(rows, "H4", self.now)

    def test_mismatch_rechecked_and_reported_without_overwrite(self):
        save(self.db, "H4", self.bars)
        changed = [dict(self.rates[0], close=4)] + self.rates[1:]
        older = [dict(changed[0], time=changed[0]["time"] - i*14400) for i in range(8, 0, -1)]
        result = sync_frame(self.db, "H4", lambda n: older+changed, self.now, False)
        self.assertEqual(result["samples"][0]["fields"]["close"], {"stored": 3, "mt5": 4, "recheck": 4})
        report = {"ok": True, "live": {"H4": result}}
        self.assertEqual(finalize(report), 2)
        self.assertEqual(report["status"], "warning")
        self.assertFalse(report["ok"])
        self.assertEqual(save(self.db, "H4", self.bars)["differences"], 0)
        self.assertEqual(finalize({"ok": False}), 1)
        self.assertEqual(finalize({"ok": True}), 0)
