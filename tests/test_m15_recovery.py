from contextlib import closing
from datetime import datetime, timedelta, timezone
from dataclasses import replace
from pathlib import Path
import json
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from semi_bot_trading.db import connect, init_db
from semi_bot_trading.config import load_config
from semi_bot_trading.m15_recovery import RecoveryProfile, execution_is_current, inspect_recovery, price_recovery
from semi_bot_trading.m15_recovery_api import register_recovery_routes
from semi_bot_trading.m15_recovery_worker import _active_attempt, _reconcile, process_m15_recovery


class M15RecoveryTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.config = SimpleNamespace(
            database=Path(temp.name) / "test.sqlite", symbol="XAUUSD",
            strategy=SimpleNamespace(line_reaction_v1_pending_intent_grace_minutes=5),
        )
        self.conn = connect(self.config.database)
        self.addCleanup(self.conn.close)
        init_db(self.conn)
        self.conn.execute(
            """INSERT INTO account_execution_controls(account_label, requested_enabled, effective_enabled, updated_at)
               VALUES ('Demo', 1, 1, 'now')""",
        )
        self.conn.commit()
        self.now = datetime(2026, 9, 7, 10, 15, tzinfo=timezone.utc)
        self.armed_at = (self.now - timedelta(hours=1)).isoformat()
        self.expiry = (self.now + timedelta(hours=2)).isoformat()
        self.candles = [
            {"time": (self.now - timedelta(minutes=15 * (21 - index))).isoformat(),
             "open": 100, "high": 102, "low": 98, "close": 101}
            for index in range(21)
        ]

    def _setup(self, key, mode):
        profile = RecoveryProfile()
        case = profile.cases[key]
        case.enabled = True
        case.entry_mode = mode
        case.config.recovery_mode = "price"
        case.config.recovery_price = 3
        case.config.limit_offset = 1
        case.config.limit_ttl_minutes = 25
        case.config.trade_sessions = ["london"]
        self.candles[-1].update(
            {"open": 101, "high": 108.5, "low": 99, "close": 108} if key.startswith("long")
            else {"open": 99, "high": 101, "low": 91.5, "close": 92}
        )
        decision, setup = inspect_recovery(
            self.conn, "XAUUSD", profile, self.candles, [], 2, 15, self.now, self.armed_at, self.expiry,
        )
        self.assertIsNotNone(setup, decision)
        return profile, setup

    def test_arm_boundary_for_all_cases(self):
        for key in ("long_buy", "long_sell", "short_buy", "short_sell"):
            profile, _ = self._setup(key, "market")
            opened = self.now - timedelta(minutes=15)
            for delay, eligible in [(0, True), (0.001, False), (156, False)]:
                arm = (opened + timedelta(seconds=delay)).isoformat()
                decision, setup = inspect_recovery(
                    self.conn, "XAUUSD", profile, self.candles, [], 2, 15, self.now, arm, self.expiry,
                )
                self.assertEqual(eligible, setup is not None, (key, decision))
            next_bar = dict(self.candles[-1], time=self.now.isoformat())
            _, setup = inspect_recovery(
                self.conn, "XAUUSD", profile, self.candles + [next_bar], [], 2, 15,
                self.now + timedelta(minutes=15), arm, self.expiry,
            )
            self.assertEqual(key, setup["case_key"])

    def test_structural_stop_covers_trigger_beyond_prior_extreme(self):
        for key, low, high, close, expected in (
            ("long_buy", 85, 96, 95, 84.8),
            ("short_sell", 104, 115, 105, 115.2),
        ):
            profile, _ = self._setup(key, "auto")
            self.candles[-1].update(low=low, high=high, close=close, open=110 if key == "short_sell" else 90)
            for atr, kind in ((15, "market"), (8, "limit")):
                profile.cases[key].config.limit_offset = 0
                _, setup = inspect_recovery(
                    self.conn, "XAUUSD", profile, self.candles, [], 2, atr, self.now, self.armed_at, self.expiry,
                )
                levels = price_recovery("preview", setup, close, tick_size=0.01)
                self.assertAlmostEqual(expected, levels["stop_loss"])
                self.assertEqual(kind, levels["metadata"]["order_type"])

    def test_four_case_matrix_and_fixed_atr_limit(self):
        for key, mode in (("long_buy", "auto"), ("long_sell", "limit"), ("short_buy", "market"), ("short_sell", "auto")):
            with self.subTest(case=key):
                _, setup = self._setup(key, mode)
                signal = setup["signal"]
                levels = price_recovery("preview", setup, signal["reference_price"], tick_size=0.01)
                buy = key.endswith("_buy")
                self.assertEqual(key.split("_")[0], signal["recovery_direction"])
                self.assertEqual(buy, levels["entry"] > levels["stop_loss"])
                self.assertEqual("market" if mode == "market" else "limit", levels["metadata"]["order_type"])
                ttl = 15 if mode == "market" else 25
                self.assertEqual((self.now + timedelta(minutes=ttl)).isoformat(), levels["expires_at"])
                if key in ("long_sell", "short_buy"):
                    self.assertEqual(15, abs(levels["entry"] - levels["stop_loss"]))
                    self.assertEqual(2, levels["risk_reward"])

    def test_max_recovery_is_per_case_and_inclusive(self):
        for key in ("long_buy", "long_sell", "short_buy", "short_sell"):
            profile, _ = self._setup(key, "market")
            for other in profile.cases.values():
                other.config.max_recovery_price = 1
            for cap, valid in ((8, False), (9, True), (10, True), (None, True)):
                with self.subTest(key=key, cap=cap):
                    profile.cases[key].config.max_recovery_price = cap
                    saved = RecoveryProfile.model_validate_json(profile.model_dump_json())
                    decision, setup = inspect_recovery(
                        self.conn, "XAUUSD", saved, self.candles, [], 2, 15, self.now, self.armed_at, self.expiry,
                    )
                    self.assertEqual(valid, setup is not None)
                    if valid:
                        self.assertEqual(cap, setup["signal"].get("max_recovery_price"))
                    else:
                        self.assertIn("Max Recovery", decision["detail"])

    def test_lower_max_overrides_min_for_each_case(self):
        for key in ("long_buy", "long_sell", "short_buy", "short_sell"):
            profile, _ = self._setup(key, "market")
            config = profile.cases[key].config
            config.recovery_price = 12
            for cap in (8, 9, 10):
                config.max_recovery_price = cap
                decision, setup = inspect_recovery(
                    self.conn, "XAUUSD", profile, self.candles, [], 2, 15, self.now, self.armed_at, self.expiry,
                )
                self.assertEqual(cap >= 9, setup is not None)
                self.assertTrue(decision["max_only"])
                self.assertEqual(cap, decision["threshold"])

    def test_dual_ended_recovery_is_rejected_with_threshold(self):
        profile, _ = self._setup("long_buy", "auto")
        self.candles[-1]["high"] = 111
        decision, setup = inspect_recovery(
            self.conn, "XAUUSD", profile, self.candles, [], 2, 15, self.now, self.armed_at, self.expiry,
        )
        self.assertIsNone(setup)
        self.assertEqual(3, decision["threshold"])
        self.assertIn("cả hai phía", decision["detail"])

    def test_group_arm_is_atomic_and_preserves_running_sessions(self):
        self.conn.execute("""INSERT INTO account_execution_controls
            (account_label, requested_enabled, effective_enabled, updated_at) VALUES ('B',1,1,'now')""")
        self.conn.commit()
        app = FastAPI()
        register_recovery_routes(app, self.config, lambda: "test")
        api = "/api/m15-recovery"
        profile, _ = self._setup("long_buy", "auto")
        with TestClient(app) as client:
            def post(action, version, **extra):
                return client.post(api + "/change", json={"action":action, "updated_at":version, **extra})
            self.assertIsNone(client.get(api).json()["updated_at"])
            draft = post("save", None, profile=profile.model_dump()).json()
            version = draft["updated_at"]
            self.assertEqual([], draft["targets"])
            self.assertEqual(422, post("arm", version, profile=profile.model_dump()).status_code)
            self.assertEqual(409, post("arm", version, accounts=["Demo","missing"], profile=profile.model_dump()).status_code)
            self.assertEqual(0, self.conn.execute("SELECT COUNT(*) FROM m15_recovery_profiles").fetchone()[0])
            self.assertEqual(version, client.get(api).json()["updated_at"])
            result = post("arm", version, accounts=["Demo","B"], profile=profile.model_dump()).json()
            self.assertEqual({"Demo","B"}, {r["account"] for r in result["targets"]})
            self.assertEqual(1, self.conn.execute("SELECT COUNT(*) FROM m15_recovery_settings").fetchone()[0])
            self.assertEqual(409, post("save", version, profile=profile.model_dump()).status_code)
            profile.cases["long_sell"].enabled = True
            self.assertEqual(422, post("apply", result["updated_at"], profile=profile.model_dump()).status_code)
            profile.cases["long_sell"].enabled = False
            profile.cases["short_buy"].enabled = True
            changed = post("apply", result["updated_at"], profile=profile.model_dump()).json()
            self.assertEqual(result["targets"], changed["targets"])
            stopped = post("stop", changed["updated_at"]).json()
            self.assertFalse(stopped["armed"])
            self.assertEqual([], stopped["targets"])
            self.assertEqual({"Demo", "B"}, set(client.get(api).json()["selected_accounts"]))
            rearmed = post("arm", stopped["updated_at"], accounts=["B"], profile=profile.model_dump()).json()
            post("stop", rearmed["updated_at"])
            self.assertEqual(["B"], client.get(api).json()["selected_accounts"])
            self.assertTrue(client.get(api).json()["profile"]["cases"]["short_buy"]["enabled"])
            self.assertEqual(404, client.post(api + "/preview", json=profile.model_dump()).status_code)
            self.assertEqual(0, self.conn.execute("SELECT COUNT(*) FROM m15_recovery_attempts").fetchone()[0])

    def _profile(self, profile):
        self.conn.execute(
            """INSERT INTO m15_recovery_profiles(account_label,symbol,config_json,armed_at,expires_at,updated_at)
               VALUES ('Demo','XAUUSD',?,?,?,?)""", (profile.model_dump_json(), self.armed_at, self.expiry, self.armed_at),
        )
        self.conn.commit()
        return self.conn.execute("SELECT * FROM m15_recovery_profiles").fetchone()

    def test_worker_and_restarted_worker_share_one_attempt_per_candle(self):
        profile, _ = self._setup("long_buy", "auto")
        self._profile(profile)
        init_db(self.conn)
        self.conn.execute("UPDATE m15_recovery_profiles SET config_json='{}'")
        self.conn.commit()
        env = SimpleNamespace(account_label="Demo", execution_enabled=True)
        with (
            patch("semi_bot_trading.m15_recovery_worker.load_recovery_inputs", return_value=(self.candles, [], 2, 15)),
            patch("semi_bot_trading.m15_recovery_worker._submit") as submit,
        ):
            process_m15_recovery(self.conn, self.config, env, Mock(), "XAUUSD", self.now)
            attempt = _active_attempt(self.conn, "Demo", "XAUUSD")
            self.assertIsNotNone(attempt)
            self.assertTrue(execution_is_current(self.conn, attempt["id"], "Demo", "XAUUSD", self.now))
            late_arm = (self.now - timedelta(minutes=12)).isoformat()
            self.conn.execute("UPDATE m15_recovery_profiles SET armed_at=?", (late_arm,))
            self.conn.execute("UPDATE m15_recovery_attempts SET armed_at=?", (late_arm,))
            self.assertFalse(execution_is_current(self.conn, attempt["id"], "Demo", "XAUUSD", self.now))
            self.conn.rollback()
            self.assertFalse(execution_is_current(self.conn, attempt["id"], "Demo", "XAUUSD", self.now + timedelta(minutes=15)))
            self.conn.execute("UPDATE m15_recovery_attempts SET status='closed'")
            self.conn.commit()
            with closing(connect(self.config.database)) as restarted:
                process_m15_recovery(restarted, self.config, env, Mock(), "XAUUSD", self.now)
            self.assertEqual(1, self.conn.execute("SELECT COUNT(*) FROM m15_recovery_attempts").fetchone()[0])
            submit.assert_called_once()

    def _retry(self, mode, quotes, apply=False):
        profile, _ = self._setup("long_buy", mode)
        profile.cases["long_buy"].config.limit_offset = 0
        self._profile(profile)
        env = SimpleNamespace(account_label="Demo", execution_enabled=True, account_profile="personal",
                              risk_per_trade_pct=1, max_spread_price=0)
        broker = Mock()
        broker.get_symbol_trade_info.return_value = {"point": 0.01}
        broker.current_price_for_side.side_effect = quotes
        with (
            patch("semi_bot_trading.m15_recovery_worker.load_recovery_inputs", return_value=(self.candles, [], 2, 15)),
            patch("semi_bot_trading.live_worker.maybe_execute_candidates") as send,
        ):
            for index in range(len(quotes)):
                if index == 1 and apply:
                    self.conn.execute("UPDATE m15_recovery_profiles SET updated_at=?", (self.now.isoformat(),))
                    self.conn.commit()
                    attempt = _active_attempt(self.conn, "Demo", "XAUUSD")
                    self.assertFalse(execution_is_current(self.conn, attempt["id"], "Demo", "XAUUSD", self.now))
                with closing(connect(self.config.database)) as restarted:
                    process_m15_recovery(restarted, self.config, env, broker, "XAUUSD", self.now)
            return send, self.conn.execute("SELECT * FROM m15_recovery_attempts").fetchone()

    def test_apply_blocks_unsent_retry(self):
        send, attempt = self._retry("market", [108, 108], apply=True)
        send.assert_called_once()
        self.assertEqual("expired", attempt["status"])

    def test_invalid_market_is_not_retried(self):
        send, attempt = self._retry("market", [140, 108])
        send.assert_not_called()
        self.assertEqual("skipped", attempt["status"])
        self.assertIn("Max SL", attempt["detail"])

    def test_quote_unavailable_can_retry(self):
        send, _ = self._retry("market", [ValueError("No quote"), 108])
        send.assert_called_once()

    def test_mt5_failure_keeps_slot_reserved(self):
        from semi_bot_trading.mt5_client import MT5BrokerClient
        broker = Mock()
        request = {"status": "pending", "created_at": self.armed_at}
        for positions, orders in [(None, ()), ((), None), (None, None)]:
            broker.mt5.positions_get.return_value = positions
            broker.mt5.orders_get.return_value = orders
            broker.bot_order_counts.side_effect = lambda *a, **kw: MT5BrokerClient.bot_order_counts(broker, *a, **kw)
            with patch("semi_bot_trading.m15_recovery_worker._record") as record:
                _reconcile(self.conn, {}, None, None, request, broker, "XAUUSD", self.now, SimpleNamespace(mt5_magic=1), 5)
                self.assertEqual("reconciliation_required", record.call_args.args[2])
        broker.mt5.positions_get.return_value = broker.mt5.orders_get.return_value = ()
        self.assertEqual((0, 0), broker.bot_order_counts("XAUUSD", magic=1))

    def test_auto_limit_survives_restart_and_never_chases_market(self):
        send, attempt = self._retry("auto", [140, 135, 108])
        self.assertEqual(2, send.call_count)
        locked = json.loads(attempt["config_json"])["locked_limit_entry"]
        for call in send.call_args_list:
            candidate = call.args[4][0]
            self.assertEqual("limit", candidate["metadata"]["order_type"])
            self.assertEqual(locked, candidate["entry"])
        self.assertEqual("skipped", attempt["status"])

    def test_repricing_after_first_quote_rejects_already_reached_limit(self):
        from semi_bot_trading.live_worker import build_execution_pricing_plan
        from semi_bot_trading.m15_recovery import PLAYBOOK, RecoveryPricingError
        _, setup = self._setup("long_buy", "auto")
        setup["config"]["limit_offset"] = 0
        candidate = {"id": "x", "playbook": PLAYBOOK, "direction": "long",
                     **price_recovery("x", setup, 140, tick_size=0.01)}
        broker = Mock()
        broker.current_price_for_side.return_value = candidate["entry"]
        broker.get_symbol_trade_info.return_value = {"point": 0.01}
        with self.assertRaisesRegex(RecoveryPricingError, "already reached"):
            build_execution_pricing_plan(broker, "XAUUSD", candidate, 0)

    def test_limit_deadline(self):
        from semi_bot_trading.m15_recovery_api import _attempt_view
        _, setup = self._setup("long_buy", "limit")
        for minutes in (5, 20, 90):
            row = dict(config_json=json.dumps(setup), signal_close=self.now.isoformat(), status="pending",
                       account_label="Demo", armed_at=self.armed_at, levels=None,
                       expires_at=(self.now + timedelta(minutes=minutes)).isoformat())
            view = _attempt_view(row, {"Demo": self.armed_at}, self.now)
            self.assertEqual((self.now + timedelta(minutes=min(25, minutes))).isoformat(), view["limit_deadline"])
            self.assertEqual("cancelling", _attempt_view(row, {}, self.now)["status"])

    def test_pending_cancellation_waits_for_broker_confirmation(self):
        profile, setup = self._setup("long_sell", "limit")
        row = self._profile(profile)
        levels = price_recovery("attempt", setup, 108)
        attempt = {
            "id": "attempt", "armed_at": self.armed_at, "expires_at": setup["expires_at"],
            "levels_json": json.dumps(levels), "config_json": json.dumps(setup), "signal_close": self.now.isoformat(),
        }
        order = {"id": "order", "status": "pending_fill", "metadata_json": '{"broker_order_id":"123"}'}
        client = Mock()
        client.get_pending_order_state.side_effect = ["pending", "pending", None, "cancelled"]
        env = SimpleNamespace(execution_enabled=True)
        with patch("semi_bot_trading.m15_recovery_worker._record") as record:
            _reconcile(self.conn, attempt, row, order, None, client, "XAUUSD", self.now, env, 5)
            client.cancel_pending_order.assert_not_called()
            expired = self.now + timedelta(minutes=25)
            _reconcile(self.conn, attempt, row, order, None, client, "XAUUSD", expired, env, 5)
            client.cancel_pending_order.assert_called_once()
            self.assertEqual("pending", record.call_args.args[2])
            _reconcile(self.conn, attempt, None, order, None, client, "XAUUSD", self.now, env, 5)
            self.assertEqual("cancelled", record.call_args.args[2])

    def test_market_panel_uses_returned_fill(self):
        self._check_market_entry(92.061)

    def test_market_panel_uses_delayed_fill_without_resending(self):
        self._check_market_entry(0)

    def test_stop_locks_only_same_case_until_new_arm(self):
        from semi_bot_trading.m15_recovery import stopped_cases
        from semi_bot_trading.m15_recovery_api import _response
        self._check_market_entry(92.061)
        def locks():
            return _response(self.conn, "XAUUSD", self.now)["targets"][0]["stopped_cases"]
        self.conn.execute("UPDATE trade_orders SET close_price=stop_loss-0.1")
        self.assertEqual(["short_buy"], locks())
        self.conn.execute("""UPDATE trade_orders SET metadata_json=json_set(metadata_json,'$.closed_by_sl',0)""")
        self.assertEqual([], locks())
        self.conn.execute("""UPDATE trade_orders SET close_price=entry_price,
                             metadata_json=json_set(metadata_json,'$.closed_by_sl',1)""")
        self.conn.execute("UPDATE m15_recovery_profiles SET updated_at=?", (self.now.isoformat(),))
        self.conn.commit()
        self.assertEqual(["short_buy"], locks())
        self.assertEqual([], stopped_cases(self.conn, "B", "XAUUSD", self.armed_at))
        from tests.test_live_worker import _make_env
        env = _make_env(account_label="Demo")
        config = replace(load_config(), database=self.config.database)
        later = self.now + timedelta(minutes=15)
        self.candles[-1]["time"] = self.now.isoformat()
        with (
            patch("semi_bot_trading.m15_recovery_worker.load_recovery_inputs", return_value=(self.candles, [], 2, 15)),
            patch("semi_bot_trading.m15_recovery_worker._submit") as submit,
        ):
            for _ in range(2):
                process_m15_recovery(self.conn, config, env, None, "XAUUSD", later)
            submit.assert_not_called()
            self.assertEqual(1, self.conn.execute("SELECT count(*) FROM m15_recovery_attempts").fetchone()[0])
            self.conn.execute("UPDATE m15_recovery_profiles SET armed_at=?", (self.now.isoformat(),))
            self.conn.commit()
            self.assertEqual([], locks())
            process_m15_recovery(self.conn, config, env, None, "XAUUSD", later)
            submit.assert_called_once()

    def _check_market_entry(self, returned_price):
        from tests.test_live_worker import _fake_client, _fake_risk_manager, _make_env
        from semi_bot_trading.live_worker import sync_closed_positions
        from semi_bot_trading.m15_recovery_api import _response
        self.now = datetime.now(timezone.utc)
        self.armed_at = (self.now - timedelta(hours=1)).isoformat()
        self.expiry = (self.now + timedelta(hours=2)).isoformat()
        self.candles[-1].update(time=(self.now - timedelta(minutes=15)).isoformat(),
                                open=99, high=101, low=91.5, close=92)
        profile = RecoveryProfile()
        case = profile.cases["short_buy"]
        case.enabled, case.entry_mode = True, "market"
        case.config.recovery_mode, case.config.recovery_price = "price", 3
        case.config.trade_sessions.append("off_hours")
        self._profile(profile)
        config = replace(load_config(), database=self.config.database)
        env = _make_env(account_label="Demo")
        def levels():
            return _response(self.conn, "XAUUSD", self.now)["attempts"][0]["levels"]
        with (
            patch("semi_bot_trading.m15_recovery_worker.load_recovery_inputs", return_value=(self.candles, [], 2, 15)),
            patch("semi_bot_trading.live_worker.build_risk_manager", return_value=_fake_risk_manager()),
            patch("semi_bot_trading.live_worker.is_weekend_no_new_trade_window", return_value=False),
            patch("semi_bot_trading.live_worker.is_overnight_no_new_trade_window", return_value=False),
        ):
            broker = _fake_client(current_price=92, open_tickets={"11111"},
                                  place_market_result={"order":11111, "deal":0, "price":returned_price, "retcode":10009})
            broker.get_market_entry_fill.side_effect = [None, {"price":92.061, "position_id":"11111"}]
            process_m15_recovery(self.conn, config, env, broker, "XAUUSD", self.now)
            self.assertEqual(not returned_price, levels()["entry_pending"])
            sync_closed_positions(self.conn, config, env, broker, "XAUUSD")
            process_m15_recovery(self.conn, config, env, broker, "XAUUSD", self.now)
            self.assertEqual(92.061, levels()["entry"])
            self.assertFalse(levels()["entry_pending"])
            self.assertEqual(92, self.conn.execute("SELECT entry_price FROM execution_requests").fetchone()[0])
            broker.place_market_order.assert_called_once()
            self.conn.execute("UPDATE trade_orders SET status='closed'")
            self.conn.commit()
            self.assertEqual(92.061, levels()["entry"])

    def test_shared_executor_sends_and_stops_opposite_limit_on_mock_mt5(self):
        from tests.test_live_worker import _fake_client, _fake_risk_manager, _make_env

        self.now = datetime.now(timezone.utc)
        self.armed_at = (self.now - timedelta(hours=1)).isoformat()
        self.expiry = (self.now + timedelta(hours=2)).isoformat()
        self.candles[-1].update(
            time=(self.now - timedelta(minutes=15)).isoformat(),
            open=101, high=108.5, low=99, close=108,
        )
        profile = RecoveryProfile()
        case = profile.cases["long_sell"]
        case.enabled, case.entry_mode = True, "limit"
        case.config.recovery_mode, case.config.recovery_price = "price", 3
        case.config.limit_offset, case.config.limit_ttl_minutes = 1, 25
        case.config.trade_sessions.append("off_hours")
        self._profile(profile)
        config = replace(load_config(), database=self.config.database)
        env = _make_env(account_label="Demo")
        broker = _fake_client(current_price=108)
        with (
            patch("semi_bot_trading.m15_recovery_worker.load_recovery_inputs", return_value=(self.candles, [], 2, 15)),
            patch("semi_bot_trading.live_worker.build_risk_manager", return_value=_fake_risk_manager()),
            patch("semi_bot_trading.live_worker.is_weekend_no_new_trade_window", return_value=False),
            patch("semi_bot_trading.live_worker.is_overnight_no_new_trade_window", return_value=False),
        ):
            for _ in range(2):
                process_m15_recovery(self.conn, config, env, broker, "XAUUSD", self.now)
            broker.place_limit_order.assert_called_once()
            broker.place_market_order.assert_not_called()
            sent = broker.place_limit_order.call_args.args[0]
            self.assertEqual(("sell", 109, 124, 79), (sent.side, sent.entry_price, sent.stop_loss, sent.take_profit))
            self.assertEqual((self.now + timedelta(minutes=25)).isoformat(), sent.expires_at)
            app = FastAPI()
            register_recovery_routes(app, config, lambda: "test")
            with TestClient(app) as client:
                api = "/api/m15-recovery"
                stopped = client.post(api + "/change", json={"action":"stop", "updated_at":self.armed_at}).json()
                self.assertEqual("cancelling", stopped["attempts"][0]["status"])
                self.assertEqual("pending", _active_attempt(self.conn, "Demo", "XAUUSD")["status"])
                self.assertEqual(409, client.post(api + "/change", json={
                    "action":"arm", "accounts":["Demo"], "profile":profile.model_dump(),
                    "updated_at":stopped["updated_at"],
                }).status_code)
            broker.get_pending_order_state.side_effect = ["pending", "cancelled"]
            process_m15_recovery(self.conn, config, env, broker, "XAUUSD", self.now)
            broker.cancel_pending_order.assert_called_once()
            self.assertEqual("cancelled", self.conn.execute("SELECT status FROM trade_orders").fetchone()[0])
