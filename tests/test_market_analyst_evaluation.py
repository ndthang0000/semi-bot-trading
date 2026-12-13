import json
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from semi_bot_trading.market_analyst import journal as j, evaluation as e, assessment as a
from semi_bot_trading.market_analyst.routes import Score
from tests.test_market_analyst_runner import packet, answer


class EvaluationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name)
        self.now = datetime(2026, 1, 1, 14, tzinfo=UTC)
        self.enterContext(patch.object(j, "connect", new=lambda write=False, connect=j.connect:
                                       connect(path/"test.db", write=write)))
        self.enterContext(patch.object(e, "flags", return_value=dict(multi_agent=True, schedule=True)))
        self.enterContext(patch.object(e.runner, "OUT", path/"calls"))
        self.enterContext(patch.object(e.runner, "login", return_value=("exe", {})))
        self.invoke = self.enterContext(patch.object(e.runner, "invoke",
            return_value=(json.dumps(answer()).encode(), {"input_tokens":100}, "test")))
        data = dict(packet(), bias="sideways")
        with j.connect(write=True) as db:
            e.freeze(db)
            for i in range(17,25):
                db.execute("INSERT INTO analyst_cases VALUES(?,?,?,?,?,?)",
                           (f"X{i}",str(i),j.encode(data),"{}","CAB",j.encode(e.card(data,None))))

    def test_full_study(self):
        for i in range(25):
            for _ in range(3):
                e.advance(self.now+timedelta(days=i))
            self.assertEqual(self.invoke.call_count,2*(i+1))
        prompts = [call.args[-1] for call in self.invoke.call_args_list]
        self.assertEqual([i for i,x in enumerate(prompts) if b"INDEPENDENT ANALYSES" in x],
                         list(range(4,40,5)))
        with j.connect(write=True) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM briefings").fetchone()[0],0)
            self.assertEqual(len(a.ready_cases(db)),8)
            for n in range(24):
                item = a.blind(db,"me")
                self.assertNotIn("variant",item)
                self.assertEqual(item["position"],n%3+1)
                body = Score(sample=item["sample"],position=item["position"],seconds=90,
                             points=[[5,2,4][n%3]]*5)
                a.record(db,"me",body,self.now)
                with self.assertRaises(ValueError):
                    a.record(db,"me",body,self.now)
                if n==22:
                    self.assertFalse(a.summary(db,"me",self.now)["means"])
            result = a.summary(db,"me",self.now)
            self.assertEqual(len(result["checks"]),5)
            self.assertEqual(result["choice"],"B")
            self.assertFalse(result["live"])
            self.assertTrue(result["blockers"])
            self.assertIsNone(a.blind(db,"me"))
            self.assertEqual(a.blind(db,"other")["position"],1)

    def test_quota_and_stop(self):
        self.invoke.side_effect = RuntimeError("Codex failed: quota")
        e.advance(self.now)
        e.advance(self.now)
        self.assertEqual(self.invoke.call_count,1)
        with j.connect(write=True) as db:
            db.execute("INSERT INTO analyst_scores VALUES('me','X17','A','[1,1,1,1,1]',90,1,'bad','today')")
        e.advance(self.now+timedelta(days=1))
        self.assertEqual(self.invoke.call_count,1)

    def test_version_and_validation(self):
        with patch.object(e,"fingerprint",return_value=("changed",{})):
            with self.assertRaises(RuntimeError):
                e.advance(self.now)
        self.invoke.assert_not_called()
        with self.assertRaises(ValueError):
            Score(sample="X17",position=2,points=[True]*5,seconds=30)
        with j.connect(write=True) as db, self.assertRaises(ValueError):
            a.record(db,"me",Score(sample="X17",points=[4]*5,seconds=40),self.now)


    def test_observations(self):
        end = self.now + timedelta(days=16)
        slots = [(t,k) for t,k,closed in e.schedule.slots(self.now,end,e.schedule.calendar()) if not closed]
        with j.connect(write=True) as db:
            db.execute("UPDATE analyst_study SET started=?", (self.now.isoformat(),))
            for i,(due,key) in enumerate(slots[:-1]):
                rid = f"{i:032x}"
                metadata = j.encode(dict(version=e.fingerprint()[0] if i else "older"))
                db.execute("INSERT INTO runs(id,source,as_of,mode,status,metadata) VALUES(?,?,?,'current','published',?)",
                           (rid,e.schedule.SOURCE,due.isoformat(),metadata))
                db.execute("INSERT INTO analyst_slots(slot,run_id) VALUES(?,?)",(key,rid))
                db.execute("INSERT INTO briefings(id,published) VALUES(?,?)",
                           (rid,(due+timedelta(seconds=601 if i==1 else 600)).isoformat()))
                db.execute("INSERT INTO scenarios(id,briefing_id,state) VALUES(?,?,'waiting')",(rid,rid))
                if i:
                    a.record(db,"me",Score(sample=rid,points=[4]*5,seconds=120),end)
            result = a.summary(db,"me",end)
            self.assertEqual(result["due"],len(slots))
            self.assertEqual(result["valid"],len(slots)-2)
            self.assertEqual(result["ontime"],len(slots)-3)
            self.assertEqual(result["median_seconds"],120)
            self.assertEqual(result["score"],4)
            self.assertFalse(result["observations"])

    def test_fixture_isolated(self):
        with j.connect(write=True) as db:
            db.execute("DELETE FROM analyst_cases")
            e.prepare_cases(db)
            e.prepare_cases(db)
            rows = db.execute("SELECT packet,chart FROM analyst_cases").fetchall()
            self.assertEqual(len(rows),8)
            for raw,chart in rows:
                data = json.loads(raw)
                self.assertEqual(data["source"],e.SOURCE)
                self.assertIn("H4",data["missing"])
                self.assertIn("D1",data["missing"])
                self.assertEqual(data["as_of"],json.loads(chart)["cutoff"])
                self.assertTrue(data["zones"])
