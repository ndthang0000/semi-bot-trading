import tempfile
import unittest
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from semi_bot_trading.analyst_reader import install
from semi_bot_trading.market_analyst import journal


class LiveReaderTests(unittest.TestCase):
    def test_only_published_reports_and_no_writes(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"journal.db"
            app = FastAPI()

            def auth():
                raise HTTPException(401)

            install(app,auth,path)
            with TestClient(app) as client:
                url = "/api/market-analyst"
                self.assertEqual(client.get(url+"/latest").status_code,401)
                app.dependency_overrides[auth] = lambda: "reader"
                self.assertEqual(client.get(url+"/latest").status_code,503)
                self.assertFalse(path.exists())
                with journal.connect(path,write=True) as db:
                    db.execute("INSERT INTO runs(id,source,mode,status) VALUES('test','mt5:XAUUSDm','current','queued')")
                before = path.read_bytes()
                self.assertTrue(client.get(url+"/evaluation").json()["readOnly"])
                self.assertIsNone(client.get(url+"/latest").json()["report"])
                self.assertEqual(client.get(url+"/briefings").json(),[])
                self.assertEqual(client.get(url+"/briefings/test").status_code,404)
                for route in ("/runs","/feedback","/evaluation/score","/briefings/test/views"):
                    self.assertIn(client.post(url+route).status_code,(404,405))
                self.assertEqual(path.read_bytes(),before)
