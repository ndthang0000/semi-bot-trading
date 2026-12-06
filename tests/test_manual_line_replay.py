from datetime import UTC, datetime, timedelta
from pathlib import Path
import unittest

from semi_bot_trading.candles import Candle, upsert_candles
from semi_bot_trading.db import connect, init_db
from tests.helpers import TemporaryDirectory
from tests.test_api import authenticated_test_client, write_test_config

MONDAY = datetime(2026, 1, 5, tzinfo=UTC)
START = MONDAY + timedelta(hours=9)
ROUTE = "/api/replay/manual-lines"


class ManualLineReplayTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.db = root / "test.sqlite3"
        config = root / "trading.toml"
        write_test_config(config, self.db)
        (root / "line-reaction-backtest.toml").write_text("""
[swing]
expiry_hours = 24
[line]
recovery_mode = "price"
recovery_price = 5
risk_reward = 2.5
min_stop_price = 8
[execution]
spread = 0.3
execution_timeframe = "M15"
""", encoding="utf-8")
        self.client = authenticated_test_client(root, config)
        self.addCleanup(self.client._semi_bot_env_patch.stop)
        self.addCleanup(self.client.close)
        with connect(self.db) as conn:
            init_db(conn)
            upsert_candles(conn, [
                Candle("XAUUSD", "H1", MONDAY + timedelta(hours=i), MONDAY + timedelta(hours=i + 1),
                       110, 118 if i < 9 else 170, 95, 112, 100, "test")
                for i in range(-20, 11)
            ])
            upsert_candles(conn, [
                Candle("XAUUSD", "M15", MONDAY + timedelta(minutes=i * 15), MONDAY + timedelta(minutes=(i + 1) * 15),
                       104 if i in (35, 36) else 110 if i < 37 else 114,
                       117 if i < 38 else 180, 100 if i < 37 else 112,
                       114 if i >= 35 else 111, 100, "test")
                for i in range(42)
            ])
            minute_times = [MONDAY + timedelta(minutes=i) for i in range(360)]
            minute_times += [START - timedelta(minutes=i) for i in range(60, -2, -1)]
            upsert_candles(conn, [
                Candle("XAUUSD", "M1", time, time + timedelta(minutes=1),
                       110, 999 if time >= START else 115, 105, 112, 10, "test")
                for time in minute_times
            ])

    def start(self):
        response = self.client.post(ROUTE, json={"start": START.isoformat()})
        self.assertEqual(response.status_code, 200, response.text)
        self.session = response.json()
        self.path = f"{ROUTE}/{self.session['id']}"
        return self.session

    def act(self, kind, **fields):
        result = self.client.post(f"{self.path}/actions", json={
            "revision": self.session["revision"], "kind": kind, **fields,
        })
        self.assertEqual(result.status_code, 200, result.text)
        self.session = result.json()
        return self.session

    def test_manual_replay_chronology_report_and_finished_review(self):
        self.start()
        chart = self.client.get(f"{self.path}/chart", params={"volume": "today"}).json()
        self.assertEqual(chart["payload"]["layers"]["candles"][-1]["close_time"], START.isoformat())
        self.assertLess(max(bar["high"] for bar in chart["payload"]["layers"]["indicator_candles"]), 170)
        profile, = chart["drawings"]
        self.assertEqual(profile["volume_profile"]["source_bar_count"], 60)
        self.assertLess(profile["volume_profile"]["profile_high"], 999)
        blocked = self.client.get(f"{self.path}/chart", params={"review_at": (START + timedelta(minutes=15)).isoformat()})
        self.assertEqual(blocked.status_code, 409)

        started = self.act("add", direction="long", price=105, reason="<b>read chart</b>")
        line, = started["lines"]
        self.assertEqual(line["state"], "armed")
        self.assertEqual([event["event"] for event in line["events"]], ["armed"])
        stale = self.client.post(f"{self.path}/actions", json={"kind": "next", "revision": 0})
        self.assertEqual(stale.status_code, 409)
        triggered = self.act("next")
        self.assertEqual(triggered["lines"][0]["state"], "triggered")
        self.assertEqual(triggered["trades"], [])
        self.assertEqual(triggered["cursor_at"], (START + timedelta(minutes=15)).isoformat())
        opened = self.act("next")
        self.assertTrue(opened["open_at_end"])
        self.assertEqual(opened["trades"][0]["opened_at"], triggered["cursor_at"])
        self.assertEqual(opened["lines"][0]["trade_id"], opened["trades"][0]["id"])
        self.assertEqual(self.act("next")["closed_count"], 1)
        final = self.act("finish")
        self.assertTrue(final["finished"])
        self.assertEqual(final["run_id"], final["id"])
        replay = self.client.get(f"{self.path}/chart", params={"review_at": triggered["cursor_at"]}).json()
        self.assertEqual(replay["payload"]["layers"]["trades"], [])
        self.assertEqual(replay["payload"]["layers"]["replay_lines"][0]["state"], "triggered")
        self.assertEqual(replay["next_at"], opened["cursor_at"])
        report = self.client.get(f"{self.path}/report")
        self.assertIn("All closed simulated trades", report.text)
        self.assertIn("&lt;b&gt;read chart&lt;/b&gt;", report.text)
        with connect(self.db) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM line_reaction_plans").fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT source FROM trade_orders").fetchone()[0], "backtest")

    def test_move_extend_cancel_and_resume_without_using_future_candles(self):
        self.start()
        first = self.act("add", direction="short", price=130)["lines"][0]
        moved = self.act("move", line_id=first["id"], price=131)["lines"][0]
        extended = self.act("extend", line_id=first["id"], hours=4)["lines"][0]
        self.assertEqual(moved["price"], 131)
        self.assertEqual(extended["expires_at"], (START + timedelta(hours=28)).isoformat())
        self.act("add", direction="long", price=100)
        self.act("cancel", line_id=first["id"])
        resumed = self.client.get(self.path).json()
        self.assertEqual(resumed, self.session)
        self.assertEqual({line["state"] for line in resumed["lines"]}, {"armed", "cancelled"})
        self.assertEqual(resumed["cursor_at"], START.isoformat())
