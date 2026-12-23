import sqlite3
import unittest
from scripts.standardize_xau import migrate


class StandardMigrationTests(unittest.TestCase):
    def setUp(self):
        self.db = db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.executescript("""
            ATTACH ':memory:' AS st;
            ATTACH ':memory:' AS backup;
            CREATE TABLE candles(id PRIMARY KEY,symbol,timeframe,open_time,close_time,open,high,low,
                close,volume,source,created_at DEFAULT CURRENT_TIMESTAMP,UNIQUE(symbol,timeframe,open_time));
            CREATE TABLE live_candles(symbol,source);
            CREATE TABLE analyst_candle_overlaps AS SELECT * FROM candles WHERE 0;
            INSERT INTO candles VALUES(1,'XAUUSD','M15',1,2,5,8,4,6,10,'mt5:XAUUSDc','old');
            CREATE TABLE backup.candles AS SELECT * FROM candles;
            CREATE TABLE st.bars AS SELECT * FROM candles;
            UPDATE st.bars SET close=7,source='mt5:XAUUSDm';
            INSERT INTO st.bars VALUES(2,'XAUUSD','M15',2,3,7,8,4,5,12,'mt5:XAUUSDm','new');
        """)

    def test_real_values_and_archive(self):
        with self.db:
            self.assertEqual(migrate(self.db),dict(total=2,archived=1,added=1))
            self.assertEqual(migrate(self.db)["archived"],0)
        self.assertEqual(self.db.execute("SELECT close,source FROM candles WHERE id=1").fetchone(),(7,"mt5:XAUUSDm"))
        self.assertEqual(self.db.execute("SELECT close,source FROM xau_legacy_archive").fetchone(),(6,"mt5:XAUUSDc"))
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("UPDATE candles SET source='mt5:XAUUSDc'")
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("INSERT INTO live_candles VALUES('XAUUSD','CSV')")
        self.db.execute("INSERT INTO live_candles VALUES('EURUSD','other')")

    def test_missing_bar_or_stale_backup(self):
        for sql in ("DELETE FROM st.bars WHERE id=1","UPDATE backup.candles SET close=9",
                    "UPDATE candles SET source='mt5:XAUUSDm'"):
            with self.assertRaises(ValueError), self.db:
                self.db.execute(sql)
                migrate(self.db)
            self.assertEqual(self.db.execute("SELECT source FROM candles").fetchone()[0],"mt5:XAUUSDc")


    def test_only_standard_run_requests(self):
        from semi_bot_trading.market_analyst.routes import RunRequest
        self.assertEqual(RunRequest().source,"mt5:XAUUSDm")
        with self.assertRaises(ValueError):
            RunRequest(source="mt5:XAUUSDc")
