import sqlite3
import unittest
from datetime import UTC, datetime, timedelta
from semi_bot_trading.market_analyst.dashboard import market_update
from semi_bot_trading.market_analyst.snapshot import references


class DashboardTests(unittest.TestCase):
    def test_previous_trading_day_excludes_sunday_stub(self):
        monday = datetime(2026,12,14,tzinfo=UTC)
        bars = [dict(open_time=(monday-timedelta(days=i)).isoformat(),
                     close_time=(monday-timedelta(days=i-1)).isoformat(),high=price,low=3690)
                for i,price in [(3,3740),(1,3741)]]
        result=references(bars,[],monday)
        self.assertEqual(result["previous_day"]["high"],3740)
        self.assertEqual(result["sunday"]["high"],3741)

    def test_update_uses_only_closed_same_feed_bars_after_publication(self):
        feed = sqlite3.connect(":memory:")
        self.addCleanup(feed.close)
        feed.row_factory=sqlite3.Row
        feed.execute("CREATE TABLE candles(symbol,source,timeframe,open_time,close_time,high,low,close)")
        start=datetime(2026,12,14,1,tzinfo=UTC)
        report=dict(as_of=start.isoformat(),published=(start+timedelta(seconds=16)).isoformat(),
                    source="mt5:XAUUSDm",briefing=dict(symbol="XAUUSD",zones=[dict(id="z",low=10,high=12)]),
                    context=dict(zones={"z":"resistance"}))
        for n,suffix,price in [(0,"m",11),(1,"m",8),(2,"c",11),(3,"m",11)]:
            feed.execute("INSERT INTO candles VALUES('XAUUSD',?,'M1',?,?,?,?,?)",
                ("mt5:XAUUSD"+suffix,(start+timedelta(minutes=n)).isoformat(),
                 (start+timedelta(minutes=n+1)).isoformat(),price,price,price))
        self.assertIsNone(market_update(feed,report,start))
        first=market_update(feed,report,start+timedelta(minutes=3))
        self.assertEqual((first["price"],first["zones"]["z"]),(8,"untested"))
        later=market_update(feed,report,start+timedelta(minutes=12))
        self.assertEqual(later["zones"]["z"],"tested")
        self.assertTrue(later["stale"])
        self.assertFalse(later["complete"])
