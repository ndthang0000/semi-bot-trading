from contextlib import closing
from datetime import UTC, datetime, timedelta
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from semi_bot_trading.db import connect, init_db
from semi_bot_trading.line_reaction import LineCreate
from semi_bot_trading.line_reaction_agent_api import register_line_agent_routes
from semi_bot_trading.line_reaction_api import create_line_draft
from tests.helpers import TemporaryDirectory

PREFIX = "/api/line-reaction-agent"
TOKEN = "test-agent-token-not-used-by-production"
HEADERS = {"Authorization": f"Bearer {TOKEN}"}


def client_for(database, account="Demo", *, allow_drafts=False, demo_identity=None):
    app = FastAPI()
    register_line_agent_routes(app, database, "XAUUSD", account, TOKEN, allow_drafts=allow_drafts,
                               demo_identity=demo_identity)
    return TestClient(app)


class LineReactionAgentApiTest(unittest.TestCase):
    def test_demo_arm_requires_verified_account_and_current_candle(self):
        with TemporaryDirectory() as directory:
            database = Path(directory) / "test.sqlite3"
            now = datetime.now(UTC) - timedelta(seconds=1)
            stamp = now.isoformat()
            with closing(connect(database)) as conn:
                init_db(conn)
                conn.execute("""INSERT INTO candles (id,symbol,timeframe,open_time,close_time,open,high,low,close,source)
                    VALUES ('bar','XAUUSD','M15',?,?,100,105,99,103,'test')""",
                    ((now - timedelta(minutes=15)).isoformat(), stamp))
                conn.execute("""INSERT INTO account_snapshots (account_label,login,server,balance,currency,snapshot_at)
                    VALUES ('Demo',42,'Exness-MT5Trial6',1000,'USD',?)""", (stamp,))
                conn.execute("""INSERT INTO account_execution_controls
                    (account_label,updated_at,heartbeat_at,effective_enabled,worker_status,open_bot_positions,pending_bot_orders,
                     broker_exposure_json)
                    VALUES ('Demo',?,?,1,'online',0,0,?)""",
                    (stamp, stamp, json.dumps({"as_of_utc": stamp, "orders": [], "positions": []})))
                conn.execute("""INSERT INTO spread_snapshots (id,account_label,symbol,broker_symbol,bid,ask,spread,snapshot_at)
                    VALUES ('q','Demo','XAUUSD','XAUUSDm',100,101,1,?)""", (stamp,))
                conn.commit()
            path = f"{PREFIX}/lines/demo-arm"
            data = {"direction": "long", "price": 100, "expires_in_minutes": 60,
                    "request_id": "demo-test-01", "candle_close_utc": stamp}
            with client_for(database) as client:
                self.assertEqual(client.post(path, headers=HEADERS, json=data).status_code, 403)
            with client_for(database, demo_identity=(99, "Exness-MT5Trial6")) as client:
                self.assertEqual(client.post(path, headers=HEADERS, json=data).status_code, 409)
            with client_for(database, demo_identity=(42, "Exness-MT5Trial6")) as client:
                self.assertEqual(client.post(path, headers=HEADERS, json={**data, "candle_close_utc": "old"}).status_code, 409)
                result = client.post(path, headers=HEADERS, json=data)
                self.assertEqual(result.status_code, 200, result.text)
                self.assertEqual(result.json()["status"], "armed")
                self.assertIsNotNone(result.json()["armed_at"])
                self.assertEqual(client.post(path, headers=HEADERS, json=data).json()["id"], result.json()["id"])
                self.assertEqual(client.post(path, headers=HEADERS, json={**data, "request_id": "demo-test-02"}).status_code, 409)
                with closing(connect(database)) as conn:
                    conn.execute("UPDATE account_execution_controls SET broker_exposure_json=NULL")
                    conn.commit()
                missing_broker = client.post(path, headers=HEADERS,
                                             json={**data, "price": 101, "request_id": "demo-test-03"})
                self.assertEqual(missing_broker.status_code, 409)
                self.assertIn("ticket-level verification", missing_broker.json()["detail"])

    def test_runner_context_expands_history_and_pins_indicators_to_m15_close(self):
        with TemporaryDirectory() as directory:
            database = Path(directory) / "test.sqlite3"
            session = datetime.now(UTC).replace(minute=0, second=0, microsecond=0) - timedelta(hours=1)
            cutoff = session + timedelta(minutes=30)
            start = session - timedelta(days=1)
            with closing(connect(database)) as conn:
                init_db(conn)
                insert_bar = """INSERT INTO candles
                    (id,symbol,timeframe,open_time,close_time,open,high,low,close,volume,source)
                    VALUES (?, 'XAUUSD', ?, ?, ?, ?, ?, ?, ?, 100, 'test')"""
                for tf, step, count in (("H1", 60, 1302), ("M15", 15, 1602)):
                    conn.executemany(insert_bar, [
                        (f"{tf}-{i}", tf, (cutoff - timedelta(minutes=(i + 1) * step)).isoformat(),
                         (cutoff - timedelta(minutes=i * step)).isoformat(), 100, 105, 99, 100)
                        for i in range(count)
                    ])
                    conn.execute(insert_bar, (f"{tf}-future", tf, cutoff.isoformat(),
                                              (cutoff + timedelta(minutes=step)).isoformat(), 900, 999, 800, 900))
                for i, opened in enumerate([
                    *(start + timedelta(minutes=i) for i in range(361)),
                    *(session + timedelta(minutes=i) for i in range(int((cutoff - session).total_seconds() / 60))),
                ]):
                    conn.execute(insert_bar, (f"m1-{i}", "M1", opened.isoformat(),
                                              (opened + timedelta(minutes=1)).isoformat(), 100, 105, 99, 100))
                conn.execute(insert_bar, ("m1-not-closed", "M1", (cutoff - timedelta(seconds=30)).isoformat(),
                                          (cutoff + timedelta(seconds=30)).isoformat(), 900, 999, 800, 900))
                for name, distance, after, kind, price in (
                    ("high-a", 75, 60, "high", 105),
                    ("high-b", 60, 45, "high", 106),
                    ("low", 45, 15, "low", 98),
                    ("future", 30, 0, "high", 999),
                ):
                    conn.execute("""INSERT INTO structure_points
                        (id,symbol,timeframe,detector,point_type,price,event_time,metadata_json)
                        VALUES (?, 'XAUUSD','M15','swing_v1',?,?,?,?)""",
                        (name, f"swing_{kind}", price, (cutoff - timedelta(minutes=distance)).isoformat(),
                         json.dumps({"swing_type": kind,
                                     "confirmed_at": (cutoff - timedelta(minutes=after)).isoformat()})))
                conn.commit()
            with client_for(database) as client, patch("semi_bot_trading.line_reaction_agent_api.datetime",
                                                       wraps=datetime) as clock:
                clock.now.return_value = cutoff + timedelta(seconds=15)
                response = client.get(f"{PREFIX}/context", headers=HEADERS, params={"include_runner_data": True})
                self.assertEqual(response.status_code, 200, response.text)
                data = response.json()
                self.assertEqual({tf: len(bars) for tf, bars in data["candles"].items()}, {"H1": 300, "M15": 600})
                for tf, ema in data["ema"].items():
                    self.assertEqual(ema["warmup_bar_count"], 1000)
                    self.assertEqual(len(ema["samples"]), 12)
                    self.assertEqual(ema["samples"][-1]["ema_200"], 100)
                    self.assertEqual(data["candles"][tf][-1]["close_time"], cutoff.isoformat())
                swings = data["swing_zigzag"]["M15"]
                self.assertEqual([point["price"] for point in swings["swings"]], [105, 106, 98])
                self.assertEqual([point["price"] for point in swings["zigzag"]], [106, 98])
                profile = data["volume_profile"]["previous_broker_day"]
                self.assertEqual(profile["source_bar_count"], 361)
                self.assertEqual(profile["volume_kind"], "tick_volume")
                self.assertEqual(len(profile["rows"]), 24)
                current = data["volume_profile"]["current_broker_day"]
                self.assertEqual(current["status"], "ready")
                self.assertEqual(current["source_bar_count"], 30)
                self.assertLess(current["profile_high"], 106)

    def test_partial_agent_credentials_leave_dashboard_available(self):
        from tests.test_api import authenticated_test_client, write_test_config

        with TemporaryDirectory() as directory:
            root = Path(directory)
            config = root / "trading.toml"
            write_test_config(config, root / "test.sqlite3")
            with patch.dict(os.environ, {"LINE_REACTION_AGENT_ACCOUNT": "Demo", "LINE_REACTION_AGENT_TOKEN": ""}):
                with self.assertLogs("semi_bot_trading.api", level="WARNING"):
                    client = authenticated_test_client(root, config)
            self.assertEqual(client.get("/api/health").status_code, 200)
            self.assertEqual(client.get(f"{PREFIX}/context", headers=HEADERS).status_code, 404)

    def test_read_routes_require_agent_token_and_scope_data(self):
        now = datetime.now(UTC)
        closed = now - timedelta(minutes=1)
        with TemporaryDirectory() as directory:
            database = Path(directory).resolve() / "test.sqlite3"
            with closing(connect(database)) as conn:
                init_db(conn)
                conn.executemany(
                    """INSERT INTO candles (id,symbol,timeframe,open_time,close_time,open,high,low,close,source)
                       VALUES (?, 'XAUUSD', 'M15', ?, ?, 100, 110, 99, ?, 'test')""",
                    [
                        ("closed", (closed - timedelta(minutes=15)).isoformat(), closed.isoformat(), 105),
                        ("forming", closed.isoformat(), (closed + timedelta(minutes=15)).isoformat(), 109),
                    ],
                )
                conn.execute(
                    """INSERT INTO account_snapshots (account_label, balance, login, snapshot_at)
                       VALUES ('Other', 200, 23456, ?), ('Demo', 100, 12345, ?)""",
                    (closed.isoformat(), closed.isoformat()),
                )
                conn.executemany(
                    """INSERT INTO line_reaction_plans
                       (id,symbol,account_label,direction,price,config_json,expires_at,created_at,updated_at)
                       VALUES (?, 'XAUUSD', ?, 'long', 100, '{}', ?, ?, ?)""",
                    [
                        (line_id, account, expiry.isoformat(), closed.isoformat(), closed.isoformat())
                        for line_id, account, expiry in [
                            ("mine", "Demo", now + timedelta(hours=1)),
                            ("theirs", "Other", now + timedelta(hours=1)),
                            ("expired", "Demo", closed),
                        ]
                    ],
                )
                conn.commit()

            with client_for(database) as client:
                self.assertEqual(client.get(f"{PREFIX}/context").status_code, 401)
                self.assertEqual(client.get(f"{PREFIX}/context", headers={"Authorization": "Bearer wrong"}).status_code, 401)
                result = client.get(f"{PREFIX}/context", headers=HEADERS)
                self.assertEqual(result.status_code, 200, result.text)
                context = result.json()
                self.assertEqual(context["closed_m15"]["close"], 105)
                self.assertEqual(context["freshness"]["quote"]["status"], "missing")
                self.assertFalse(context["analysis_ready"])
                self.assertEqual(context["account_snapshot"]["balance"], 100)
                self.assertNotIn("login", context["account_snapshot"])
                self.assertEqual([line["id"] for line in context["lines"]], ["mine"])
                mine = client.get(f"{PREFIX}/lines/mine", headers=HEADERS)
                self.assertEqual(mine.json()["status"], "draft")
                self.assertEqual(client.get(f"{PREFIX}/lines/theirs", headers=HEADERS).status_code, 404)
                past = client.get(f"{PREFIX}/candles", headers=HEADERS, params={
                    "timeframe": "M15", "as_of_utc": (closed - timedelta(seconds=1)).isoformat(),
                })
                self.assertEqual(past.json()["candles"], [])
                self.assertEqual(client.get(f"{PREFIX}/candles", headers=HEADERS, params={
                    "timeframe": "M15", "limit": 101,
                }).status_code, 422)
                self.assertEqual(client.get(f"{PREFIX}/candles", headers=HEADERS, params={
                    "timeframe": "M15", "as_of_utc": "invalid",
                }).status_code, 422)

    def test_draft_permission_and_idempotency_are_enforced_by_the_api(self):
        with TemporaryDirectory() as directory:
            database = Path(directory).resolve() / "test.sqlite3"
            anchor = datetime.now(UTC) - timedelta(days=2)
            with closing(connect(database)) as conn:
                init_db(conn)
                conn.execute("""INSERT INTO candles (id,symbol,timeframe,open_time,close_time,open,high,low,close,source)
                                VALUES ('last','XAUUSD','M15',?,?,100,110,99,105,'test')""",
                             (anchor.isoformat(), (anchor + timedelta(minutes=15)).isoformat()))
                conn.executemany("INSERT INTO account_execution_controls (account_label, updated_at) VALUES (?, ?)",
                                 [(account, datetime.now(UTC).isoformat()) for account in ["Demo", "Other"]])
                conn.commit()
            path = f"{PREFIX}/lines/drafts"
            draft = {"direction": "long", "price": 3400, "expires_in_minutes": 60, "request_id": "test-line-01"}

            with client_for(database) as client:
                self.assertEqual(client.post(path, headers=HEADERS, json=draft).status_code, 403)

            with client_for(database, allow_drafts=True) as client:
                self.assertEqual(client.post(path, json=draft).status_code, 401)
                self.assertEqual(client.post(path, headers=HEADERS, json={**draft, "account": "Other"}).status_code, 422)
                result = client.post(path, headers=HEADERS, json=draft)
                self.assertEqual(result.status_code, 200, result.text)
                line_id = result.json()["id"]
                self.assertEqual(result.json()["config"]["recovery_mode"], "session_price")
                self.assertEqual(result.json()["visual_start"], anchor.isoformat())
                self.assertEqual(result.json()["visual_end"], result.json()["expires_at"])
                detail = client.get(f"{PREFIX}/lines/{line_id}", headers=HEADERS)
                self.assertEqual(detail.json()["id"], line_id)
                retry = client.post(path, headers=HEADERS, json=draft)
                self.assertEqual(retry.json()["id"], line_id)
                conflict = client.post(path, headers=HEADERS, json={**draft, "price": 3500})
                self.assertEqual(conflict.status_code, 409)

            with client_for(database, "Other", allow_drafts=True) as client:
                other = client.post(path, headers=HEADERS, json=draft)
                self.assertEqual(other.status_code, 200, other.text)
                self.assertNotEqual(other.json()["id"], line_id)

            with closing(connect(database)) as conn:
                rows = conn.execute(
                    "SELECT account_label, status, armed_at, signal_json FROM line_reaction_plans ORDER BY account_label"
                ).fetchall()
            self.assertEqual([tuple(row) for row in rows], [("Demo", "draft", None, None), ("Other", "draft", None, None)])

    def test_context_distinguishes_stored_online_from_fresh_heartbeat(self):
        with TemporaryDirectory() as directory:
            database = Path(directory) / "test.sqlite3"
            now = datetime.now(UTC)
            stale = (now - timedelta(days=4)).isoformat()
            with closing(connect(database)) as conn:
                init_db(conn)
                conn.execute("""INSERT INTO candles (id,symbol,timeframe,open_time,close_time,open,high,low,close,source)
                             VALUES ('old','XAUUSD','M15',?,?,100,110,99,105,'test')""",
                             ((now - timedelta(days=4, minutes=15)).isoformat(), stale))
                conn.execute("""INSERT INTO spread_snapshots (id,account_label,symbol,broker_symbol,bid,ask,spread,snapshot_at)
                             VALUES ('old','Demo','XAUUSD','XAUUSD',105,106,1,?)""", (stale,))
                conn.execute("""INSERT INTO account_execution_controls (account_label,worker_status,heartbeat_at,updated_at)
                             VALUES ('Demo','online',?,?)""", (stale, stale))
                conn.commit()
            with client_for(database) as client:
                first = client.get(f"{PREFIX}/context", headers=HEADERS).json()
                self.assertEqual(first["worker_snapshot"]["worker_status"], "stale")
                self.assertEqual(first["worker_snapshot"]["reported_worker_status"], "online")
                self.assertEqual({item["status"] for item in first["freshness"].values()}, {"stale"})
                self.assertFalse(first["analysis_ready"])

                fresh = (now - timedelta(seconds=5)).isoformat()
                with closing(connect(database)) as conn:
                    conn.execute("UPDATE candles SET open_time=?, close_time=? WHERE id='old'",
                                 ((now - timedelta(minutes=15, seconds=5)).isoformat(), fresh))
                    conn.execute("UPDATE spread_snapshots SET snapshot_at=? WHERE id='old'", (fresh,))
                    conn.execute("UPDATE account_execution_controls SET heartbeat_at=? WHERE account_label='Demo'", (fresh,))
                    conn.commit()
                second = client.get(f"{PREFIX}/context", headers=HEADERS).json()
                self.assertEqual(second["worker_snapshot"]["worker_status"], "online")
                self.assertEqual({item["status"] for item in second["freshness"].values()}, {"fresh"})
                self.assertFalse(second["analysis_ready"])
                self.assertEqual(second["analysis_blockers"], ["atr_m15_unavailable", "atr_h1_unavailable"])
                with closing(connect(database)) as conn:
                    for tf, minutes in (("M15", 15), ("H1", 60)):
                        conn.executemany(
                            """INSERT INTO candles (id,symbol,timeframe,open_time,close_time,open,high,low,close,source)
                               VALUES (?, 'XAUUSD', ?, ?, ?, 100,110,99,105,'test')""",
                            [(f"{tf}-{i}", tf, (now - timedelta(minutes=minutes * (i + 1), seconds=5)).isoformat(),
                              (now - timedelta(minutes=minutes * i, seconds=5)).isoformat())
                             for i in range(1, 17)],
                        )
                    conn.commit()
                third = client.get(f"{PREFIX}/context", headers=HEADERS, params={"include_runner_data": True}).json()
                self.assertTrue(third["analysis_ready"])
                self.assertEqual(third["candles"]["M15"][-1]["close_time"], fresh)
                self.assertEqual(third["management"], [])

    def test_trade_reads_are_account_scoped_and_include_partial_evidence(self):
        with TemporaryDirectory() as directory:
            database = Path(directory) / "test.sqlite3"
            now = datetime.now(UTC).isoformat()
            with closing(connect(database)) as conn:
                init_db(conn)
                conn.execute("""INSERT INTO trade_ideas (id,symbol,direction,playbook,status,suggested_stop_loss)
                                VALUES ('idea','XAUUSD','long','line_reaction_v1','executed',100)""")
                conn.execute("""INSERT INTO line_reaction_plans
                                (id,symbol,account_label,direction,price,config_json,expires_at,created_at,updated_at)
                                VALUES ('line','XAUUSD','Demo','long',110,'{}',?,?,?)""", (now, now, now))
                conn.execute("""INSERT INTO trade_orders
                                (id,trade_idea_id,account_label,symbol,side,order_type,status,stop_loss,quantity,source,metadata_json)
                                VALUES ('mine','idea','Demo','XAUUSD','long','market','filled',110,1,'live',
                                '{"broker_position_id":12345,"candidate_metadata":{"line_id":"line"},"initial_stop_loss":100,
                                  "partial_take_profit":{"done":true,"remaining_volume_estimate":0.5}}'),
                                ('pending','idea','Demo','XAUUSD','long','limit','pending_fill',100,1,'live',
                                 '{"broker_order_id":"98765","candidate_metadata":{"line_id":"line"}}'),
                                ('theirs','idea','Other','XAUUSD','long','market','filled',110,1,'live',
                                 '{"broker_position_id":"23456"}')""")
                expires = (datetime.now(UTC) + timedelta(minutes=30)).isoformat()
                exposure = {"as_of_utc": now, "positions": [{"ticket": "12345", "volume": 0.5}],
                            "orders": [{"ticket": "98765", "volume": 1, "price_open": 110,
                                        "sl": 100, "tp": 125, "expires_at": expires}]}
                conn.execute("""INSERT INTO account_execution_controls
                    (account_label,updated_at,broker_exposure_json) VALUES ('Demo',?,?)""", (now, json.dumps(exposure)))
                conn.execute("""INSERT INTO account_execution_commands
                                (id, account_label, command_type, status, requested_at, idempotency_key, payload_json)
                                VALUES ('be','Demo','break_even_trade_position','pending',?,'be','{"trade_order_id":"mine"}')""",
                             (now,))
                conn.commit()
            with client_for(database) as client:
                base = f"{PREFIX}/trades"
                self.assertEqual(client.get(f"{base}/mine").status_code, 401)
                self.assertEqual(client.get(f"{base}/23456", headers=HEADERS).status_code, 404)
                result = client.get(f"{base}/12345", headers=HEADERS)
                self.assertEqual(result.status_code, 200, result.text)
                trade = result.json()
                self.assertEqual(client.get(f"{base}/mine", headers=HEADERS).json(), trade)
                self.assertEqual(trade["line"]["id"], "line")
                self.assertEqual(trade["initial_stop_loss"], 100)
                self.assertTrue(trade["partial"]["done"])
                self.assertEqual(trade["remaining_volume_estimate"], 0.5)
                self.assertEqual(trade["commands"][0]["status"], "pending")
                self.assertEqual(trade["broker_record"]["volume"], 0.5)
                pending = client.get(f"{base}/98765", headers=HEADERS).json()
                self.assertEqual(pending["line"]["id"], "line")
                self.assertEqual(pending["broker_record"]["status"], "pending")
                self.assertEqual(pending["broker_record"]["expires_at"], expires)
                with closing(connect(database)) as conn:
                    exposure["as_of_utc"] = (datetime.now(UTC) - timedelta(minutes=2)).isoformat()
                    conn.execute("UPDATE account_execution_controls SET broker_exposure_json=? WHERE account_label='Demo'",
                                 (json.dumps(exposure),))
                    conn.commit()
                self.assertIsNone(client.get(f"{base}/98765", headers=HEADERS).json()["broker_record"])

    def test_retry_of_legacy_draft_keeps_old_default_config(self):
        with TemporaryDirectory() as directory:
            database = Path(directory) / "test.sqlite3"
            now = datetime.now(UTC)
            request = {"direction": "long", "price": 3400, "expires_in_minutes": 60, "request_id": "legacy-line-01"}
            with closing(connect(database)) as conn:
                init_db(conn)
                conn.execute("INSERT INTO account_execution_controls (account_label, updated_at) VALUES ('Demo', ?)",
                             (now.isoformat(),))
                conn.commit()
                legacy = create_line_draft(conn, LineCreate(
                    account_labels=["Demo"], direction="long", price=3400, expires_in_minutes=60,
                    client_request_id="mcp:legacy-line-01",
                ), now)
            with client_for(database, allow_drafts=True) as client:
                result = client.post(f"{PREFIX}/lines/drafts", headers=HEADERS, json=request)
                self.assertEqual(result.status_code, 200, result.text)
                self.assertEqual(result.json()["id"], legacy["id"])
                self.assertEqual(result.json()["config"]["recovery_mode"], "average_body")
                explicit = client.post(f"{PREFIX}/lines/drafts", headers=HEADERS,
                                       json={**request, "config": {"recovery_mode": "session_price"}})
                self.assertEqual(explicit.status_code, 409)
