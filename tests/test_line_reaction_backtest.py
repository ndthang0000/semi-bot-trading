from datetime import UTC, datetime, timedelta
import sqlite3
import unittest

from semi_bot_trading.config import load_config
from semi_bot_trading.line_reaction import LineConfig, validate_line_market_stop
from semi_bot_trading.line_reaction_backtest import (
    FibonacciLineSettings, LineSimulation, SimulatedOrder, SimulationOptions, SwingLineSettings, fibonacci_lines,
    run_line_reaction_backtest, settle_execution_bar, swing_lines,
)


MONDAY = datetime(2026, 1, 5, tzinfo=UTC)
CONFIG = LineConfig(recovery_mode="session_price", risk_reward=2.5)


def candle(open_time, minutes, *, opening=110, low=108, high=115, close=111):
    return dict(open_time=open_time.isoformat(), close_time=(open_time + timedelta(minutes=minutes)).isoformat(),
                open=opening, low=low, high=high, close=close)


def plan(now, config=CONFIG):
    return {
        "id": "line", "direction": "long", "price": 105,
        "armed_at": (now - timedelta(hours=1)).isoformat(),
        "expires_at": (now + timedelta(days=3)).isoformat(),
        "config": config.model_dump(), "pivot_at": (now - timedelta(hours=8)).isoformat(),
        "pivot_price": 100,
    }


class TestLineReactionBacktest(unittest.TestCase):
    def test_swings_use_real_confirmation_close_and_requested_offsets(self):
        h1 = [
            candle(MONDAY + timedelta(hours=i), 60, high=high, low=low)
            for i, (high, low) in enumerate(((120, 104), (130, 100), (122, 102)))
        ]
        config = load_config()
        self.assertFalse(swing_lines(h1[:2], config.symbol, 1, 0, CONFIG))
        lines = swing_lines(h1, config.symbol, 1, 0, CONFIG)
        self.assertEqual({(line["direction"], line["price"]) for line in lines}, {("long", 105), ("short", 125)})
        for line in lines:
            self.assertEqual(line["armed_at"], (MONDAY + timedelta(hours=3)).isoformat())
            self.assertEqual(datetime.fromisoformat(line["expires_at"]) - datetime.fromisoformat(line["armed_at"]),
                             timedelta(days=3))

    def test_weaker_same_side_pivot_is_skipped_without_repainting_earlier_arm(self):
        h1 = [
            candle(MONDAY + timedelta(hours=i), 60, high=high, low=low)
            for i, (high, low) in enumerate(zip(
                (120, 130, 125, 127, 124, 136, 126, 124, 122, 128, 121),
                (90, 91, 92, 93, 94, 95, 96, 89, 97, 98, 99),
            ))
        ]
        options = SimulationOptions(0.3)
        candidates = swing_lines(h1, "XAUUSD", 1, 0, CONFIG)
        sim = LineSimulation(options, [])
        for line in candidates:
            sim.arm(datetime.fromisoformat(line["armed_at"]), line)
        outcomes = {event["pivot_price"]: event for event in sim.events}
        self.assertEqual(outcomes[130]["event"], "armed")
        self.assertEqual(outcomes[127]["event"], "line_swing_skipped")
        self.assertEqual(outcomes[127]["reference_swing_id"], outcomes[130]["line_id"])
        self.assertEqual(outcomes[136]["event"], "armed")
        self.assertEqual(outcomes[89]["event"], "armed")
        self.assertEqual(outcomes[128]["event"], "armed")
        prefix = swing_lines(h1[:6], "XAUUSD", 1, 0, CONFIG)
        self.assertEqual(prefix, [line for line in candidates if line["armed_at"] <= h1[5]["close_time"]])

    def test_fibonacci_uses_confirmed_leg_size_direction_and_levels(self):
        pivots = [
            {**plan(MONDAY + timedelta(hours=i+10)), "id": f"p{i}", "direction": side,
             "pivot_price": level, "pivot_at": (MONDAY + timedelta(hours=i)).isoformat()}
            for i, (side, level) in enumerate((("long", 100), ("short", 220), ("long", 50), ("short", 210)))
        ]
        settings = FibonacciLineSettings()
        self.assertEqual(fibonacci_lines(pivots[:2], settings), [])
        lines = fibonacci_lines(pivots, settings)
        self.assertEqual(len(lines), 4)
        for actual, (side, price, endpoint, origin) in zip(lines, [
            ("short", 135.0, 2, 1), ("short", 155.06, 2, 1),
            ("long", 130.0, 3, 2), ("long", 111.12, 3, 2),
        ]):
            self.assertEqual(actual["direction"], side)
            self.assertAlmostEqual(actual["price"], price)
            self.assertEqual(actual["armed_at"], pivots[endpoint]["armed_at"])
            self.assertEqual(actual["fibonacci"]["start_price"], pivots[origin]["pivot_price"])
        self.assertEqual(fibonacci_lines(pivots[:3], settings), lines[:2])

    def test_fibonacci_levels_share_wave_without_overlap_and_use_wave_start_to_invalidate(self):
        now = MONDAY + timedelta(hours=9)
        start = {**plan(now), "id": "low"}
        end = {**plan(now+timedelta(hours=1)), "id": "high", "direction": "short",
               "pivot_price": 260, "pivot_at": now.isoformat()}
        lines = fibonacci_lines([start, end], FibonacciLineSettings())
        settings = SwingLineSettings(overlap_atr=1, breakout_atr=1, breakout_closes=0)
        sim = LineSimulation(SimulationOptions(0.3), [], settings)
        armed = datetime.fromisoformat(end["armed_at"])
        for line in lines:
            sim.arm(armed, line, 30)
        self.assertEqual(len(sim.armed), 2)
        sim.invalidate_breakouts(armed+timedelta(hours=1), close=180, h1_atr=30)
        self.assertEqual(len(sim.armed), 2)
        sim.invalidate_breakouts(armed+timedelta(hours=2), close=68, h1_atr=30)
        self.assertEqual(len(sim.armed), 0)
        self.assertEqual(sim.events[-1]["breakout_reference_price"], 100)

    def test_custom_swing_offset_and_expiry(self):
        h1 = [
            candle(MONDAY + timedelta(hours=i), 60, high=high, low=low)
            for i, (high, low) in enumerate(((120, 104), (130, 100), (122, 102)))
        ]
        settings = SwingLineSettings(price_offset=3, expiry_hours=24)
        lines = swing_lines(h1, "XAUUSD", 1, 0, CONFIG, settings)
        self.assertEqual({(line["direction"], line["price"]) for line in lines}, {("long", 103), ("short", 127)})
        for line in lines:
            self.assertEqual(datetime.fromisoformat(line["expires_at"]) - datetime.fromisoformat(line["armed_at"]),
                             timedelta(hours=24))

    def test_full_run_has_same_prefix_when_future_prices_and_spreads_are_added(self):
        self.addCleanup((db := sqlite3.connect(":memory:")).close)
        db.row_factory = sqlite3.Row
        db.executescript("""
            CREATE TABLE candles(symbol, timeframe, open_time, close_time, open, low, high, close, volume);
            CREATE TABLE spread_snapshots(id, snapshot_at, spread, symbol, account_label);
        """)
        def insert(tf, bar):
            db.execute("INSERT INTO candles VALUES('XAUUSD',?,?,?,?,?,?,?,NULL)",
                       (tf, bar["open_time"], bar["close_time"], bar["open"], bar["low"],
                        bar["high"], bar["close"]))
        for hour, low in enumerate((106, 107, 106, 104, 100, 104, 105, 106, 107)):
            insert("H1", candle(MONDAY + timedelta(hours=hour), 60, low=low, high=120 + hour))
        for i in range(38):
            bar = candle(MONDAY + timedelta(minutes=15 * i), 15)
            if i in {35, 36}:
                bar.update(open=104, low=100, close=114)
            insert("M15", bar)
        options = SimulationOptions(0.3, slippage=0.1, seed=42, spread_account="Demo",
                                    execution_timeframe="M15")
        end = (MONDAY + timedelta(hours=9, minutes=30)).isoformat()
        config = load_config()
        _, initial = run_line_reaction_backtest(db, config, "XAUUSD", 100, options, CONFIG, end=end)
        self.assertEqual([x["at"] for x in initial if x["event"] == "triggered"],
                         [(MONDAY + timedelta(hours=9, minutes=15)).isoformat()])
        self.assertEqual([x["at"] for x in initial if x["event"] == "filled"],
                         [(MONDAY + timedelta(hours=9, minutes=15)).isoformat()])
        sent = next(x for x in initial if x["event"] == "sent")
        self.assertAlmostEqual(sent["tp"] - sent["planned_entry"], (sent["planned_entry"] - sent["sl"]) * 2.5)
        insert("M15", candle(MONDAY + timedelta(hours=9, minutes=30), 15, high=150))
        db.execute("INSERT INTO spread_snapshots VALUES (1,?,3.5,'XAUUSD','Demo')",
                   ((MONDAY + timedelta(hours=9, minutes=31)).isoformat(),))
        _, extended = run_line_reaction_backtest(db, config, "XAUUSD", 100, options, CONFIG)
        self.assertEqual(initial, [event for event in extended if event["at"] <= end])

    def test_limit_checks_ask_and_rejects_favorable_same_bar_ordering(self):
        now = MONDAY + timedelta(hours=8)
        sim = LineSimulation(SimulationOptions(0.3), [])
        line = plan(now, LineConfig(recovery_mode="session_price", risk_reward=2.5, limit_offset=2))
        sim.signal = line, {"signal_close_time": now.isoformat(), "reference_price": 110,
                            "structural_stop": 100, "h1_atr": 10}
        for i, low in enumerate((107.8, 107.6)):
            opened = now + timedelta(minutes=i)
            bar = candle(opened, 1, low=low, high=145)
            sim.on_execution_bar(bar, opened, opened + timedelta(minutes=1))
            if i == 0:
                self.assertIsNone(sim.order.entry)
        self.assertEqual(sim.order.entry, 108)
        self.assertEqual(sim.counts["ambiguous_bar"], 1)
        self.assertFalse(sim.trades)

    def test_short_stop_uses_same_quote_basis_as_simulated_ask_exit(self):
        now = MONDAY + timedelta(hours=8)
        for basis, expected_offset in (("bid", 0.70), ("mid", 0.35)):
            with self.subTest(basis=basis):
                sim = LineSimulation(SimulationOptions(0.70, ohlc_basis=basis), [])
                line = {**plan(now), "direction": "short"}
                sim.signal = line, {"signal_close_time": now.isoformat(), "reference_price": 110,
                                    "structural_stop": 120.50, "h1_atr": 16}
                sim.send(now, 110, 0.70)
                self.assertAlmostEqual(sim.order.levels["stop_loss"], 120.50 + expected_offset)
                opened = now + timedelta(minutes=1)
                sim.on_execution_bar(candle(opened, 1, opening=110, low=109, high=120.40),
                                     opened, opened + timedelta(minutes=1))
                self.assertIsNotNone(sim.order)
                self.assertFalse(sim.trades)

    def test_minimum_lot_cannot_exceed_simulated_budget(self):
        now = MONDAY + timedelta(hours=8)
        sim = LineSimulation(SimulationOptions(0.3, initial_balance=200, daily_loss_pct=5), [])
        sim.signal = plan(now), {"signal_close_time": now.isoformat(), "reference_price": 110,
                                 "structural_stop": 100, "h1_atr": 12}
        sim.send(now, 110, 0.3)
        self.assertIsNone(sim.order)
        self.assertEqual(sim.counts["entry_gate_min_lot_attempts"], 1)

    def test_m15_rollover_uses_m1_or_the_m15_open_when_m1_is_incomplete(self):
        opened = MONDAY + timedelta(hours=21, minutes=45)
        cutoff = opened + timedelta(minutes=5)
        close = opened + timedelta(minutes=15)
        coarse = candle(opened, 15, opening=110, low=90)
        self.addCleanup((db := sqlite3.connect(":memory:")).close)
        db.row_factory = sqlite3.Row
        db.execute("CREATE TABLE candles(symbol, timeframe, open_time, close_time, open, low, high, close, volume)")
        for i in range(6):
            minute = candle(opened + timedelta(minutes=i), 1, opening=112 if i == 5 else 110,
                            low=90 if i == 5 else 108)
            db.execute("INSERT INTO candles VALUES('XAUUSD','M1',?,?,?,?,?,?,NULL)",
                       (minute["open_time"], minute["close_time"], minute["open"], minute["low"],
                        minute["high"], minute["close"]))
        for complete in (True, False):
            with self.subTest(complete=complete):
                if not complete:
                    db.execute("DELETE FROM candles WHERE open_time=?", (opened.isoformat(),))
                sim = LineSimulation(SimulationOptions(0.3, execution_timeframe="M15"), [])
                earlier = opened - timedelta(hours=1)
                levels = {"entry": 110, "stop_loss": 100, "take_profit": [135], "risk_reward": 2.5, "metadata": {}}
                sim.order = SimulatedOrder(plan(earlier), {"signal_close_time": earlier.isoformat()}, levels,
                                           earlier, close, 0.1, 110, earlier, "open")
                settle_execution_bar(db, "XAUUSD", sim, coarse, opened, close)
                trade, = sim.trades
                self.assertEqual(trade.status, "overnight_flatten")
                self.assertEqual(trade.exit_time, (cutoff if complete else opened).isoformat())
                self.assertEqual(trade.exit_price, 112 if complete else 110)
                counter = "overnight_m1_boundary_bars" if complete else "overnight_m15_open_fallbacks"
                self.assertEqual(sim.counts[counter], 1)

    def test_spread_cannot_see_future_or_reuse_stale_quotes(self):
        now = MONDAY + timedelta(hours=8)
        current = now - timedelta(seconds=30)
        future = now + timedelta(seconds=10)
        sim = LineSimulation(SimulationOptions(0.3, spread_account="Demo"), [(current, 0.5), (future, 0.8)])
        self.assertEqual(sim.spread_at(now), 0.5)
        self.assertEqual(sim.spread_at(now + timedelta(seconds=100)), 0.3)

    def test_strong_h1_close_invalidates_active_swing_and_unfilled_order(self):
        now = MONDAY + timedelta(hours=8)
        sim = LineSimulation(SimulationOptions(0.3), [], SwingLineSettings(breakout_atr=0.5, breakout_closes=0))
        long = plan(now)
        short = {**plan(now), "id": "short", "direction": "short", "pivot_price": 140, "price": 135}
        sim.arm(now, long, 20)
        sim.arm(now, short, 20)

        sim.invalidate_breakouts(now + timedelta(hours=1), close=96, h1_atr=20)
        self.assertIn(long["id"], sim.armed)
        sim.invalidate_breakouts(now + timedelta(hours=2), close=90, h1_atr=20)
        self.assertNotIn(long["id"], sim.armed)
        self.assertIn(short["id"], sim.armed)

        trigger_at = now + timedelta(hours=2)
        pending = plan(trigger_at, LineConfig(recovery_mode="session_price", risk_reward=2.5, limit_offset=2))
        sim.signal = pending, {"signal_close_time": trigger_at.isoformat(), "reference_price": 110,
                               "structural_stop": 100, "h1_atr": 10}
        sim.send(trigger_at, 110, 0.3)
        self.assertIsNotNone(sim.order)
        self.assertIsNone(sim.order.entry)
        sim.invalidate_breakouts(trigger_at + timedelta(minutes=15), close=89, h1_atr=20)
        self.assertIsNone(sim.order)
        self.assertEqual(sim.events[-1]["previous_state"], "pending")

    def test_two_adverse_h1_closes_require_unbroken_hours_after_arm(self):
        now = MONDAY + timedelta(hours=8)
        sim = LineSimulation(SimulationOptions(0.3), [], SwingLineSettings(breakout_atr=0, breakout_closes=2))
        short = {**plan(now), "id": "short", "direction": "short", "pivot_price": 140, "price": 136,
                 "armed_at": now.isoformat()}
        sim.arm(now, short, 20)
        for hour, close in ((0, 143), (1, 142), (3, 143), (4, 140), (5, 141)):
            sim.invalidate_breakouts(now + timedelta(hours=hour), close=close, h1_atr=20)
            self.assertIn(short["id"], sim.armed)
        sim.invalidate_breakouts(now + timedelta(hours=6), close=143, h1_atr=20)
        self.assertNotIn(short["id"], sim.armed)
        self.assertEqual(sim.events[-1]["reason"], "consecutive_h1_closes")
        self.assertEqual(sim.events[-1]["consecutive_closes"], 2)

    def test_overlap_keeps_current_expiry_and_allows_distinct_or_opposite_lines(self):
        now = MONDAY + timedelta(hours=8)
        sim = LineSimulation(SimulationOptions(0.3), [])
        original = plan(now)
        sim.arm(now, original, 20)
        later = now + timedelta(hours=1)
        duplicate = {**plan(later), "id": "duplicate", "price": 109}
        sim.arm(later, duplicate, 20)
        self.assertEqual(sim.events[-1]["event"], "line_overlap_skipped")
        self.assertEqual(sim.events[-1]["kept_line_id"], original["id"])
        self.assertEqual(sim.armed[original["id"]]["expires_at"], original["expires_at"])
        sim.arm(later, {**duplicate, "id": "distinct", "price": 115}, 20)
        sim.arm(later, {**duplicate, "id": "opposite", "direction": "short"}, 20)
        self.assertEqual(set(sim.armed), {"line", "distinct", "opposite"})
        disabled = LineSimulation(SimulationOptions(0.3), [], SwingLineSettings(overlap_atr=0, breakout_atr=0, breakout_closes=0))
        disabled.arm(now, original, 20)
        disabled.arm(later, duplicate, 20)
        disabled.invalidate_breakouts(later, close=80, h1_atr=20)
        self.assertEqual(set(disabled.armed), {"line", "duplicate"})

    def test_market_rejects_disjoint_floor_and_cap_and_excess_drift(self):
        with self.assertRaisesRegex(ValueError, "Max SL is below Min SL"):
            validate_line_market_stop(3000, 2992, 1, 6, 8)
        validate_line_market_stop(3000, 2992, 1, 8, 8)
        with self.assertRaisesRegex(ValueError, "outside validated SL geometry"):
            validate_line_market_stop(3000.01, 2992, 1, 8, 8)

    def test_market_signal_over_max_sl_waits_for_limit_before_filling(self):
        now = MONDAY + timedelta(hours=8)
        sim = LineSimulation(SimulationOptions(0.30), [])
        sim.signal = plan(now), {"signal_close_time": now.isoformat(), "reference_price": 120,
                                 "structural_stop": 100, "h1_atr": 15}
        sim.on_execution_bar(candle(now, 1, opening=120, low=116, high=121), now, now + timedelta(minutes=1))
        self.assertIsNone(sim.order.entry)
        self.assertEqual(115, sim.order.levels["entry"])
        self.assertEqual(100, sim.order.levels["stop_loss"])
        opened = now + timedelta(minutes=1)
        sim.on_execution_bar(candle(opened, 1, opening=116, low=114, high=117), opened, opened + timedelta(minutes=1))
        self.assertEqual(115, sim.order.entry)

    def test_max_sl_limit_survives_minimum_lot_gate(self):
        now = MONDAY + timedelta(hours=8)
        sim = LineSimulation(SimulationOptions(0.30, initial_balance=1000), [])
        sim.signal = plan(now), {"signal_close_time": now.isoformat(), "reference_price": 120,
                                 "structural_stop": 100, "h1_atr": 15}
        sim.send(now, 120, 0.30)
        self.assertIsNone(sim.order)
        self.assertEqual(115, sim.signal[1]["max_sl_limit"])
        sim.send(now + timedelta(minutes=1), 109.50, 0.30)
        self.assertIsNone(sim.order)
        self.assertEqual(1, sim.counts["entry_gate_geometry_attempts"])
