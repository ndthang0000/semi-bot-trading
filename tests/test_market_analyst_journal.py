import json
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from semi_bot_trading.market_analyst import journal as j, routes, worker, runner
from semi_bot_trading.market_analyst.snapshot import parse
from semi_bot_trading.market_analyst.tracker import track
from semi_bot_trading.market_analyst.validation import validate
from tests.test_market_analyst_runner import answer, packet


class JournalTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(j, "ENV", "DEV"))
        switches = self.enterContext(patch("semi_bot_trading.market_analyst.controls.flags",
                                return_value=dict(module=True,schedule=True,overlay=True,multi_agent=True)))
        self.enterContext(patch.object(routes,"flags",switches))
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/"journal.db"
        root = self.path.parent/"test-dev"
        self.variant_path = root / "flags.json"
        self.enterContext(patch("semi_bot_trading.market_analyst.operations.SWITCHES", self.variant_path))
        (root/"config").mkdir(parents=True)
        (root/"config/trading.toml").write_text("[test]")
        self.enterContext(patch.object(j,"ROOT",root))
        self.feed = sqlite3.connect(":memory:")
        self.addCleanup(self.feed.close)
        self.feed.row_factory = sqlite3.Row
        self.feed.execute("CREATE TABLE candles(symbol,source,timeframe,open_time,close_time,high,low,close)")
        self.t = parse(packet()["as_of"])
        self.source = packet()["source"]
        app = FastAPI()
        routes.install(app,lambda:"tester",self.path)
        self.api = TestClient(app)
        self.addCleanup(self.api.close)
        self.url = "/api/market-analyst"

    def at(self, minutes):
        return self.t + timedelta(minutes=minutes)

    def publish(self, minute=0, target=3400, current=False):
        data = packet()
        data["as_of"] = self.at(minute).isoformat()
        data["choices"]["Z1_up"]["target"] = data["zones"]["Z2"]["low"] = target
        b,_ = validate(json.dumps(answer() | {"summary":"Hồi " + "nhẹ "*minute}),
                       data,self.at(minute+1))
        b.replay = not current
        with j.connect(self.path,write=True) as db:
            run = j.enqueue(db,self.source,self.at(minute),"current" if current else "replay")
            self.assertTrue(j.claim(db,run["id"]))
            item = dict(source=self.source,briefing=b.model_dump(mode="json"))
            with patch.object(j,"now",return_value=self.at(minute+1).isoformat()):
                j.publish(db,run["id"],item)
                j.publish(db,run["id"],item)
            return run["id"],item["briefing"]["scenarios"][0]["id"]

    def bar(self, minute, low, high, close, tf="M15"):
        start = self.at(minute-(15 if tf=="M15" else 60))
        self.feed.execute("INSERT INTO candles VALUES(?,?,?,?,?,?,?,?)",
                          ("XAUUSD",self.source,tf,start.isoformat(),self.at(minute).isoformat(),high,low,close))

    def replay(self, *minutes):
        for m in minutes:
            with j.connect(self.path,write=True) as db:
                track(db,self.feed,self.at(m))
        with j.connect(self.path) as db:
            return [tuple(r) for r in db.execute("SELECT at,kind,details FROM scenario_events ORDER BY rowid")]

    def test_no_invalidation_until_contact(self):
        self.publish()
        for minute in (15,30,45,60):
            self.bar(minute,3280,3290,3285)
        self.bar(60,3280,3290,3285,"H1")
        self.bar(75,3301,3309,3308)
        self.assertEqual([e[1] for e in self.replay(60,75)],["waiting","testing","confirmed"])
        self.bar(90,3300,3321,3310)
        self.replay(90)
        with j.connect(self.path) as db:
            self.assertEqual(tuple(db.execute("SELECT mfe,mae FROM analyst_excursions").fetchone()),(13,8))

    def test_publication_minute_excluded_but_first_hour_close_valid(self):
        self.publish(current=True)
        for minute in range(1,16):
            low = 3301 if minute in (1,6) else 3309
            self.feed.execute("INSERT INTO candles VALUES(?,?,?,?,?,?,?,?)",
                ("XAUUSD",self.source,"M1",self.at(minute-1).isoformat(),self.at(minute).isoformat(),3311,low,3310))
        self.bar(15,3301,3311,3310)
        for minute in (30,45,60):
            self.bar(minute,3290,3310,3298)
        self.bar(60,3290,3311,3298,"H1")
        events=self.replay(15,60)
        self.assertEqual([e[1] for e in events],["waiting","testing","confirmed","invalidated"])
        self.assertEqual(events[1][0],self.at(6).isoformat())
        self.assertEqual(events[-1][0],self.at(60).isoformat())

    def test_restart_matches_bulk(self):
        self.publish()
        self.bar(15,3307,3310,3309)
        self.bar(30,3302,3307,3304)
        self.bar(45,3301,3410,3310)
        self.bar(60,3310,3401,3390)
        self.bar(60,3301,3410,3390,"H1")
        steps = self.replay(15,30,30,45,60,240)
        self.assertEqual([s[1] for s in steps],["waiting","approaching","testing","confirmed","completed"])
        self.path = self.path.with_name("bulk.db")
        self.publish()
        self.assertEqual(steps,self.replay(240,240))

    def test_ambiguous_and_gap(self):
        self.publish()
        self.bar(15,3301,3310,3308)
        self.bar(60,3290,3401,3299)
        self.bar(60,3290,3401,3299,"H1")
        self.assertEqual([r[1] for r in self.replay(240)],
                         ["waiting","testing","confirmed","gap"])
        for minute in (30,45):
            self.bar(minute,3302,3310,3309)
        self.assertEqual([r[1] for r in self.replay(240,240)],
                         ["waiting","testing","confirmed","ambiguous"])

    def test_after_publication_only(self):
        self.publish(current=True)
        self.bar(15,3301,3310,3308)
        self.bar(30,3390,3400,3398)
        self.assertEqual([r[1] for r in self.replay(30,240)],["waiting","gap"])
        with j.connect(self.path) as db:
            self.assertEqual(db.execute("SELECT state FROM scenarios").fetchone()[0],"incomplete")

    def test_h1_arriving_after_m15(self):
        self.publish()
        for m in (15,30,45,60):
            self.bar(m,3290 if m==60 else 3301,3310,3299 if m==60 else 3308)
        self.bar(75,3301,3401,3400)
        self.assertEqual(self.replay(60,75)[-1][1],"pending_data")
        self.bar(60,3290,3310,3299,"H1")
        recovered = self.replay(75,90)
        self.assertEqual(recovered[-1][1],"invalidated")
        self.path = self.path.with_name("full.db")
        self.publish()
        self.assertEqual(recovered,self.replay(90))

    def test_late_expiry_candle(self):
        self.publish()
        for m in range(15,240,15):
            self.bar(m,3301,3310,3308)
            if m%60==0:
                self.bar(m,3301,3310,3308,"H1")
        self.assertEqual(self.replay(240)[-1][1],"pending_data")
        self.bar(240,3301,3401,3400)
        self.bar(240,3301,3401,3400,"H1")
        self.assertEqual(self.replay(245)[-1][1],"completed")

    def test_terminal_lineage_is_point_in_time(self):
        _,first = self.publish()
        for m in (15,30,45,60):
            self.bar(m,3290,3310,3299)
        self.bar(60,3290,3310,3299,"H1")
        self.assertEqual(self.replay(60)[-1][1],"invalidated")
        _,new = self.publish(75)
        _,earlier = self.publish(30)
        with j.connect(self.path) as db:
            roots = dict(db.execute("SELECT id,root FROM scenarios"))
        self.assertEqual(roots[new],new)
        self.assertEqual(roots[earlier],first)

    def test_export_failure_does_not_lose_context(self):
        folder = self.path.parent/"reports"
        snap = dict(source=self.source,data_hash="test",blockers=[])
        connect = j.connect
        with connect(self.path,write=True) as db:
            run = j.enqueue(db,self.source,self.t)
        with patch.object(j,"connect",lambda **kw:connect(self.path,**kw)), patch.object(
                j,"DB",self.path), patch.object(runner,"OUT",folder), patch.object(
                worker,"feed",return_value=sqlite3.connect(":memory:")), patch.object(
                worker,"build_snapshot",return_value=snap), patch.object(
                runner,"prepare",return_value=(packet(),b"research","hash")), patch.object(
                runner,"login",return_value=("codex",{})), patch.object(
                runner,"reserve",return_value=folder/"job"), patch.object(
                runner,"invoke",return_value=(json.dumps(answer()),None)) as call:
            (folder/"job").mkdir(parents=True)
            with patch.object(runner,"write",side_effect=OSError("disk")):
                worker.work(run["id"])
            self.assertFalse((folder/"job"/"failed.json").exists())
            self.assertFalse((folder/"job"/"approved.json").exists())
            query = dict(source=self.source,symbol="XAUUSD",as_of_utc=self.at(15).isoformat())
            self.assertEqual(runner.prior(folder,query)["run"],"job")
            worker.repair_exports()
            self.assertTrue((folder/"job"/"approved.json").is_file())
            call.assert_called_once()

    def test_swing_resolves_first_anchor_and_rejects_wrong_price(self):
        first,second = self.at(-120).isoformat(),self.at(-60).isoformat()
        candles = [dict(open_time=t,open=3300,low=lo,high=3310,close=3305)
                   for t,lo in ((first,3200),(second,3290))]
        anchors = [{"time":first,"side":"low","price":3200},{"time":second,"side":"high","price":3310}]
        snap = {"frames":{"H1":{"candles":candles}},"legacy_packet":{"legs":{"H1":{"anchors":anchors}}}}
        item = dict(as_of=self.t.isoformat(),briefing={"evidence":{
            "E1":"H1 Swing E = 3200 · "+second, "E2":"H1 Swing B = 3310 · "+second,
            "E3":"H1 Swing E = 3199 · "+second}})
        bars = routes.match_bars(snap,item)
        self.assertEqual(bars["E1"]["open_time"],first)
        self.assertEqual(bars["E2"]["open_time"],second)
        self.assertNotIn("E3",bars)

    def test_history_versions_feedback(self):
        a,first = self.publish()
        b,second = self.publish(15)
        c,third = self.publish(30,3399)
        self.assertEqual(self.api.get(self.url+"/briefings/"+b).json()["changes"],{})
        latest = self.api.get(self.url+"/latest?mode=replay").json()["report"]
        self.assertEqual(latest["previous_id"],b)
        self.assertEqual(latest["tracking"][0]["version"],2)
        self.assertEqual(latest["tracking"][0]["parent"],second)
        self.assertEqual(latest["tracking"][0]["root"],first)
        self.assertIsNone(self.api.get(self.url+"/latest").json()["report"])
        self.assertEqual(len(self.api.get(self.url+"/briefings?mode=replay").json()),3)
        self.assertEqual(self.api.get(self.url+"/scenarios/"+third+"/events").json()["state"],"waiting")
        self.assertEqual(self.api.post(self.url+"/feedback",json=dict(briefing_id=a,rating="useful")).status_code,201)
        self.assertEqual(self.api.get(self.url+"/briefings/"+a).json()["tracking"][0]["version"],1)

    def test_analyst_panel_evidence_and_feedback(self):
        rid,_ = self.publish()
        bar = dict(open_time=self.at(-60).isoformat(),open=3300,low=3299,high=3310,close=3305)
        snapshot = {"frames":{"H1":{"candles":[bar]}}}
        item = dict(as_of=self.t.isoformat(),briefing={"evidence":{
            "E1":"Impulse H1 · "+bar["open_time"], "E2":"Swing H4 · "+bar["open_time"],
            "E3":"H1 · "+self.t.isoformat(),"E4":"No timestamp"}})
        bars = routes.match_bars(snapshot,item)
        self.assertEqual(bars,{"E1":dict(**bar,tf="H1",origin="snapshot")})
        for rating in ("missing_zone","too_many_zones","wrong_context"):
            response = self.api.post(self.url+"/feedback",json=dict(briefing_id=rid,rating=rating,note="DEV"))
            self.assertEqual(response.status_code,201)
        self.assertEqual(self.api.get(self.url+"/briefings/"+rid).json()["tracking"][0]["state"],"waiting")

    def test_duplicate_and_recovery(self):
        def submit(_):
            return self.api.post(self.url+"/runs",json={"as_of":self.t.isoformat()})
        with ThreadPoolExecutor(2) as pool:
            a,b = pool.map(submit,[1,2])
        self.assertEqual(a.status_code,202)
        self.assertEqual(a.json()["id"],b.json()["id"])
        with j.connect(self.path,write=True) as db:
            self.assertTrue(j.claim(db))
            self.assertIsNone(j.claim(db))
            db.execute("UPDATE runs SET started='2000'")
            self.assertIsNone(j.claim(db))
        self.assertEqual(self.api.get(self.url+"/runs/"+a.json()["id"]).json()["error"],"interrupted")
        self.assertNotEqual(submit(3).json()["id"],a.json()["id"])
        self.assertEqual(self.api.get(self.url+"/latest?mode=replay").json()["last_failure"]["error"],"interrupted")

    def test_boundaries(self):
        for bad in ({"prompt":"x"},{"source":"LIVE"},{"as_of":"2026-01-01T00:01:00Z"},{"as_of":"2099-01-01T00:00:00Z"}):
            self.assertEqual(self.api.post(self.url+"/runs",json=bad).status_code,422)
        for _ in range(11):
            r = self.api.post(self.url+"/runs",json={})
        self.assertEqual(r.status_code,429)
        self.assertEqual(self.api.get(self.url+"/briefings/missing").status_code,404)

    def test_worker_failure_preserves_report(self):
        rid,_ = self.publish()
        with j.connect(self.path,write=True) as db:
            job = j.enqueue(db,self.source,self.at(15))
        connect = j.connect
        with patch.object(j,"connect",lambda path=self.path, **kw: connect(path, **kw)), patch.object(
                worker,"feed",side_effect=sqlite3.OperationalError("private details")):
            with self.assertRaises(sqlite3.OperationalError):
                worker.work(job["id"])
        data = self.api.get(self.url+"/latest?mode=replay").json()
        self.assertEqual(data["report"]["id"],rid)
        self.assertEqual(data["last_failure"]["error"],"OperationalError")

    def test_worker_publish_and_dedup(self):
        body = dict(as_of=self.t.isoformat())
        rid = self.api.post(self.url+"/runs",json=body).json()["id"]
        connect = j.connect
        snap = dict(source=self.source,data_hash="fixture",blockers=[])
        folder = self.path.parent/"artifacts"
        with patch.object(j,"connect",lambda path=self.path, **kw: connect(path, **kw)), patch.object(
                worker,"feed",return_value=sqlite3.connect(":memory:")), patch.object(
                worker,"build_snapshot",return_value=snap), patch.object(
                runner,"prepare",return_value=(packet(),b"research","skill")), patch.object(
                runner,"login",return_value=("codex",{})), patch.object(
                runner,"reserve",return_value=folder), patch.object(
                runner,"invoke",return_value=(json.dumps(answer()),{"input_tokens":8},"test-model")) as call:
            folder.mkdir()
            self.assertTrue(worker.work().is_file())
            self.assertEqual(self.api.post(self.url+"/runs",json=body).json()["id"],rid)
            self.assertIsNone(worker.work())
            call.assert_called_once()
        row = self.api.get(self.url+"/runs/"+rid).json()
        self.assertEqual(row["status"],"published")
        self.assertEqual(row["metadata"]["model"],"test-model")
        self.assertEqual(row["metadata"]["usage"]["input_tokens"],8)
        with j.connect(self.path) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM snapshots").fetchone()[0],1)

    def test_v2_publication_and_reader(self):
        self.variant_path.write_text('{"analyst_version":"v2"}')
        d = packet()
        d.update(contract="v2", events={}, coverage="none", facts={"E2": {"group":"a"}})
        d["zones"]["Z1"]["counter"]=["E1"]
        a=answer()
        a.update(summary_refs=["E2"],recap=[],zone_notes=[dict(zone="Z1",basis=["E2"],challenge="E1",why="Gần đáy",weakness="Đà giảm mạnh")])
        a["scenarios"][0]["watch"]="Quan sát rút chân"
        rid = self.api.post(self.url+"/runs",json={"as_of":self.t.isoformat()}).json()["id"]
        connect = j.connect
        folder=self.path.parent/"v2"
        folder.mkdir()
        with patch.object(j,"connect",lambda path=self.path, **kw: connect(path, **kw)), patch.object(
                worker,"feed",return_value=sqlite3.connect(":memory:")), patch.object(
                worker,"build_snapshot",return_value=dict(source=self.source,data_hash="fixture",blockers=[])), patch.object(
                runner,"prepare",return_value=(d,b"research","skill")), patch.object(
                runner,"login",return_value=("codex",{})), patch.object(
                runner,"reserve",return_value=folder), patch.object(
                runner,"invoke",return_value=(json.dumps(a),None,"test")) as call:
            self.assertTrue(worker.work().is_file())
            call.assert_called_once()
        detail=self.api.get(self.url+"/briefings/"+rid).json()
        self.assertEqual(detail["review"]["notes"]["Z1"]["why"],"Gần đáy")
        self.assertEqual(detail["review"]["watch"]["Z1_up"],"Quan sát rút chân")
