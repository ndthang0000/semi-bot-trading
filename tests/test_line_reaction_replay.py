from contextlib import closing
from dataclasses import replace
import sqlite3
import unittest

from semi_bot_trading.backtest import BacktestResult, BacktestTrade, clear_backtest_trades, persist_backtest_result
from semi_bot_trading.chart import load_chart_trades
from semi_bot_trading.db import init_db
from semi_bot_trading.line_reaction_replay import (
    censor_future_trades, list_backtest_line_runs, replay_backtest_lines, save_backtest_line_events,
)


class TestBacktestLineReplay(unittest.TestCase):
    def test_replay_uses_only_selected_runs_events_available_at_cutoff(self):
        with closing(sqlite3.connect(":memory:")) as conn:
            conn.row_factory = sqlite3.Row
            init_db(conn)
            conn.executemany(
                """INSERT INTO backtest_runs
                   (id,symbol,strategy_timeframe,context_timeframe,candle_limit,engine,lookahead_guard)
                   VALUES (?,'XAUUSD','M15','H1',100,'line-reaction','closed candles')""",
                [("selected",), ("other",)],
            )
            common = {"line_id": "swing", "direction": "long", "line_price": 100}
            start = "2026-12-02T08:00:00+00:00"
            armed = "2026-12-02T09:00:00+00:00"
            triggered = "2026-12-02T09:15:00+00:00"
            filled = "2026-12-02T09:16:00+00:00"
            ends = "2026-12-02T10:00:00+00:00"
            items = [
                {**common, "event": "armed", "at": armed, "pivot_at": start, "expires_at": ends},
                {**common, "event": "triggered", "at": triggered, "signal": {"reference_price": 103}},
                {**common, "event": "filled", "at": filled},
                {**common, "event": "closed", "at": ends, "reason": "take_profit"},
            ]
            save_backtest_line_events(conn, "selected", items)
            save_backtest_line_events(conn, "selected", items)
            save_backtest_line_events(conn, "other", [{**items[0], "line_id": "other-line"}])
            self.assertEqual(len(list_backtest_line_runs(conn, "XAUUSD")), 2)
            self.assertEqual(replay_backtest_lines(conn, "selected", "XAUUSD", start, start, []), [])
            line, = replay_backtest_lines(conn, "selected", "XAUUSD", start, armed, [])
            self.assertEqual((line["state"], line["trade_id"]), ("armed", None))
            self.assertEqual(len(line["events"]), 1)
            trade = {"id": "order", "metadata": {"line_id": "swing", "pnl": 25}, "closed_at": ends,
                     "status": "target_hit", "close_price": 120, "pnl": 25, "pnl_r": 2.5}
            line, = replay_backtest_lines(conn, "selected", "XAUUSD", start, filled, [trade])
            self.assertEqual((line["state"], line["trade_id"]), ("open", "order"))
            self.assertIsNone(line["ended_at"])
            self.assertEqual(len(line["events"]), 3)
            censor_future_trades([trade], filled)
            self.assertEqual(trade["status"], "filled")
            self.assertIsNone(trade["pnl_r"])
            self.assertNotIn("pnl", trade["metadata"])
            line, = replay_backtest_lines(conn, "selected", "XAUUSD", start, ends, [trade])
            self.assertEqual((line["state"], line["ended_at"]), ("closed", ends))
            conn.execute("DELETE FROM backtest_runs WHERE id='selected'")
            self.assertEqual(conn.execute("SELECT count(*) FROM backtest_line_events WHERE run_id='selected'").fetchone()[0], 0)


    def test_persisted_orders_follow_close_then_open_boundary_in_replay(self):
        with closing(sqlite3.connect(":memory:")) as conn:
            conn.row_factory = sqlite3.Row
            init_db(conn)
            start = "2026-12-02T08:00:00+00:00"
            opened = "2026-12-02T09:00:00+00:00"
            closed = "2026-12-02T10:00:00+00:00"
            next_step = "2026-12-02T10:15:00+00:00"
            line = {"line_id": "market-line", "direction": "long", "line_price": 100}
            market_events = [
                {**line, "event": "armed", "at": start, "pivot_at": start, "expires_at": next_step},
                {**line, "event": "triggered", "at": opened},
                {**line, "event": "sent", "at": opened, "order_type": "market", "phase": "open"},
                {**line, "event": "filled", "at": opened, "phase": "open"},
                {**line, "event": "closed", "at": closed, "phase": "open", "reason": "overnight_flatten"},
            ]
            market = BacktestTrade(
                playbook="line_reaction_v1", direction="long", status="overnight_flatten", signal_time=opened,
                entry_time=opened, exit_time=closed, entry_price=103, stop_loss=95, take_profit=123,
                exit_price=107, pnl_r=0.5, setup_id="market-line", score=1, risk_reward=2.5,
                primary_zone_id=None, related_zone_ids=[], trigger_point_ids=[], reason=[],
                metadata={"line_id": "market-line", "entry_phase": "open", "exit_phase": "open"},
            )
            run = BacktestResult([market], 10, 10, "closed candles", 0.3, 0, True, 0, 0,
                                 "XAUUSD", "M15", "H1", "line-reaction", "market")
            persist_backtest_result(conn, run, 100, line_events=market_events)

            def read_replay(run_id, cutoff):
                trades = load_chart_trades(conn, "XAUUSD", start, cutoff, backtest_run_id=run_id)
                visible = censor_future_trades(trades, cutoff)
                replayed, = replay_backtest_lines(conn, run_id, "XAUUSD", start, cutoff, visible)
                return visible, replayed

            for run_id in ("market", "legacy"):
                if run_id == "legacy":
                    legacy = replace(market, metadata={"line_id": "market-line"})
                    events = [{k: v for k, v in event.items() if k != "phase"} for event in market_events]
                    persist_backtest_result(conn, replace(run, trades=[legacy], run_id=run_id), 100,
                                            line_events=events)
                visible, replayed = read_replay(run_id, opened)
                self.assertEqual(visible, [])
                self.assertEqual(replayed["state"], "triggered")
                self.assertIsNone(replayed["trade_id"])
                visible, replayed = read_replay(run_id, closed)
                self.assertEqual(replayed["state"], "open")
                self.assertIsNone(visible[0]["closed_at"])
                visible, replayed = read_replay(run_id, next_step)
                self.assertEqual(replayed["state"], "closed")
                self.assertEqual(visible[0]["closed_at"], closed)

            limit = replace(market, status="weekend_flatten",
                            metadata={"line_id": "market-line", "order_type": "limit", "entry_phase": "close"})
            market_events[2].update(at=start, order_type="limit")
            market_events[3].update(phase="close")
            persist_backtest_result(conn, replace(run, trades=[limit], run_id="limit"), 100,
                                    line_events=market_events)
            visible, replayed = read_replay("limit", opened)
            self.assertEqual(replayed["state"], "open")
            self.assertEqual(visible[0]["opened_at"], opened)

            realtime = load_chart_trades(conn, "XAUUSD", start, next_step)
            self.assertEqual({trade["status"] for trade in realtime}, {"overnight_flatten", "weekend_flatten"})
            persist_backtest_result(conn, replace(run, symbol="EURUSD", run_id="other"), 100,
                                    line_events=market_events)
            clear_backtest_trades(conn, "XAUUSD")
            self.assertEqual(list_backtest_line_runs(conn, "XAUUSD"), [])
            self.assertEqual(load_chart_trades(conn, "XAUUSD", start, next_step), [])
            self.assertEqual({row[0] for row in conn.execute("SELECT DISTINCT run_id FROM backtest_line_events")},
                             {"other"})
            persist_backtest_result(conn, run, 100, line_events=market_events)
            self.assertEqual(len(load_chart_trades(conn, "XAUUSD", start, next_step)), 1)
