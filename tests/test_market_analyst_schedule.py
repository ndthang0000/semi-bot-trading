import json
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from semi_bot_trading.market_analyst import schedule as s, journal as j, worker
from semi_bot_trading.market_analyst.snapshot import parse

MIN = timedelta(minutes=1)


class ScheduleTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(j, "ENV", "DEV"))
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        root = Path(td.name)
        self.path = root/"journal.db"
        self.enterContext(patch.object(s.runner,"OUT",root/"reports"))
        self.enterContext(patch.object(s,"STATUS",root/"status.json"))
        self.cfg = s.calendar()
        self.due = parse("2026-12-07T00:00:00Z")
        with j.connect(self.path):
            pass

    def acquire(self, minutes=1, fresh=True):
        now = self.due+minutes*MIN
        with j.connect(self.path,write=True) as db:
            return s.acquire(db,now,self.due,self.cfg,now.replace(minute=now.minute//15*15) if fresh else None)

    def slot(self):
        with j.connect(self.path) as db:
            return dict(db.execute("SELECT * FROM analyst_slots").fetchone())

    def fail(self,error):
        with j.connect(self.path,write=True) as db:
            db.execute("UPDATE runs SET status='failed',error=? WHERE status='running'",(error,))

    def test_separate_dst_weeks(self):
        for date, hours in [("2026-03-02",[0,7,12]),("2026-03-16",[0,7,11]),
                            ("2026-04-01",[0,6,11]),("2026-10-28",[0,7,11])]:
            day = parse(date+"T00:00:00Z")
            self.assertEqual([t.hour for t,k,r in s.slots(day,day+1439*MIN,self.cfg) if not r],hours)

    def test_holiday_weekend_and_override(self):
        self.assertEqual(s.upcoming(parse("2026-12-24T18:00:00Z"),self.cfg)["at"],
                         "2026-12-28T00:00:00+00:00")
        self.cfg["closed_slots"]=["2026-12-07/asia"]
        self.assertIsNone(self.acquire())
        self.assertEqual(self.slot()["reason"],"holiday")

    def test_sleep_and_stale(self):
        self.assertIsNone(self.acquire(8,False))
        self.assertEqual(self.slot()["reason"],"awaiting_closed_candles")
        self.assertTrue(self.acquire(30))
        self.assertEqual(self.slot()["attempts"],1)

    def test_missed(self):
        self.assertIsNone(self.acquire(31))
        self.assertEqual(self.slot()["state"],"missed")
        self.assertIsNone(self.acquire(32))

    def test_new_holiday_while_waiting_or_retrying(self):
        for retry in (False,True):
            self.path = self.path.with_name(f"closed-{retry}.db")
            self.cfg=s.calendar()
            self.acquire(1,retry)
            if retry:
                self.fail("Codex failed: network")
            self.cfg["closed_dates"]=[self.due.date().isoformat()]
            self.assertIsNone(self.acquire(6))
            self.assertEqual(self.slot()["state"],"skipped")
            self.assertEqual(self.slot()["reason"],"holiday")

    def test_duplicate_tasks_and_retry(self):
        with ThreadPoolExecutor(2) as pool:
            jobs = list(pool.map(self.acquire,[1,1]))
        self.assertEqual(sum(bool(job) for job in jobs),1)
        self.fail("Codex failed: network")
        self.assertTrue(self.acquire(6))
        self.fail("TimeoutExpired")
        self.assertIsNone(self.acquire(11))
        self.assertEqual(self.slot()["attempts"],2)
        self.assertEqual(self.slot()["state"],"failed")

    def test_quota_or_auth_never_retries(self):
        for reason in ("Codex failed: quota","ChatGPT login required","daily analyst budget exhausted"):
            self.path = self.path.with_name(self.path.stem+"x.db")
            self.assertTrue(self.acquire())
            self.fail(reason)
            self.assertIsNone(self.acquire(7))
            self.assertEqual(self.slot()["reason"],reason)

    def test_interrupted_after_claim(self):
        self.acquire()
        with j.connect(self.path,write=True) as db:
            db.execute("UPDATE runs SET started='2000'")
        self.assertIsNone(self.acquire(16))
        self.assertEqual(self.slot()["reason"],"interrupted")

    def test_sqlite_lock_then_resume(self):
        with j.connect(self.path,write=True):
            db = sqlite3.connect(self.path,timeout=0.02)
            try:
                with self.assertRaisesRegex(sqlite3.OperationalError,"locked"):
                    db.execute("BEGIN IMMEDIATE")
            finally:
                db.close()
        self.assertTrue(self.acquire(6))

    def test_freshness_one_feed(self):
        feed = sqlite3.connect(":memory:")
        self.addCleanup(feed.close)
        feed.execute("CREATE TABLE candles(symbol,source,timeframe,open_time,close_time)")
        for tf in ("M1","H1","M15"):
            feed.execute("INSERT INTO candles VALUES('XAUUSD',?,?,?,?)",
                         (s.SOURCE,tf,"",self.due.isoformat()))
        self.assertEqual(s.fresh(feed,self.due+6*MIN),self.due)
        self.assertIsNone(s.fresh(feed,self.due+8*MIN))
        feed.execute("UPDATE candles SET source='other' WHERE timeframe='H1'")
        self.assertIsNone(s.fresh(feed,self.due))

    def test_health_and_manual_budget(self):
        job = self.acquire()
        self.fail("Codex failed: quota")
        with j.connect(self.path,write=True) as db:
            db.execute("INSERT INTO analyst_maps VALUES(?,?)",(job["id"],'[{"low":3300}]'))
            db.execute("UPDATE runs SET artifact='2026-12-07-01'")
            info = s.health(db,s.SOURCE,self.due)
            self.assertEqual(info["python_map"]["zones"][0]["low"],3300)
            self.assertEqual(info["manual_remaining"],3)
            self.assertIsNone(s.health(db,"mt5:XAUUSDc",self.due)["python_map"])
            for i in range(2,5):
                task = j.enqueue(db,s.SOURCE,parse("2026-01-01T00:00:00Z")+15*i*MIN)
                db.execute("UPDATE runs SET artifact=? WHERE id=?",(f"2026-12-07-0{i}",task["id"]))
            self.assertEqual(s.health(db,s.SOURCE,self.due)["manual_remaining"],0)

    def test_worker_no_login_leaves_python_map(self):
        at = datetime.now(UTC)
        cutoff = at.replace(minute=at.minute//15*15,second=0,microsecond=0)
        connect = j.connect
        with connect(self.path,write=True) as db:
            run = j.enqueue(db,s.SOURCE,cutoff,"current")
            job = j.claim(db,run["id"])
        snap = dict(blockers=[],data_hash="snapshot")
        with patch.object(j,"connect",lambda **kw:connect(self.path,**kw)), patch.object(
                worker,"feed",return_value=sqlite3.connect(":memory:")),patch.object(
                worker,"build_snapshot",return_value=snap),patch.object(s,"python_map",return_value=[{"low":3001}]),patch.object(
                s.runner,"execute",side_effect=RuntimeError("ChatGPT login required")):
            with self.assertRaisesRegex(RuntimeError,"login"):
                worker.run_claimed(job)
        with connect(self.path) as db:
            info = s.health(db,s.SOURCE,at)
            self.assertIsNone(info["last_success"])
            self.assertEqual(info["python_map"]["zones"][0]["low"],3001)

