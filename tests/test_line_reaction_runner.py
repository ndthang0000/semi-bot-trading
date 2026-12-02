from contextlib import closing
import json
from pathlib import Path
import unittest
from unittest.mock import Mock

from semi_bot_trading.line_reaction_runner import Decision, journal_connection, process_snapshot, thread_from_output
from tests.helpers import TemporaryDirectory


def snapshot(*, trades=None, filled=0, ready=True, candle_status="fresh"):
    return {
        "account_label": "Demo",
        "symbol": "XAUUSD",
        "closed_m15": {"close_time": "2026-11-27T19:30:00+00:00"},
        "freshness": {"closed_m15": {"status": candle_status}},
        "analysis_ready": ready,
        "analysis_blockers": [] if ready else ["quote"],
        "worker_snapshot": {"open_bot_positions": filled, "pending_bot_orders": 0},
        "management": trades if trades is not None else [],
    }


class LineReactionRunnerTest(unittest.TestCase):
    def test_next_snapshot_includes_original_thesis_for_the_matching_armed_group(self):
        proposal = {"direction": "long", "price": 100, "zone": "99-101",
                    "evidence": "Prior swing", "invalidation": "Close below 99"}
        decision = Decision(decision="PROPOSE_LINES", trade_id=None, reason="Retest",
                            details=json.dumps({"proposals": [proposal]}))
        run = Mock(return_value=("thread-a", decision.model_dump_json(), None))
        apply = Mock(return_value=[{"ok": True, "direction": "long", "price": 100, "result": "group-a"}])
        with closing(journal_connection(Path(":memory:"))) as conn:
            self.assertEqual(process_snapshot(conn, snapshot(), run, apply), "completed")
            later = snapshot()
            later["closed_m15"]["close_time"] = "2026-11-27T20:00:00+00:00"
            later["lines"] = [{"id": "member-a", "client_group_id": "group-a"},
                              {"id": "member-b", "client_group_id": "group-b"}]
            self.assertEqual(process_snapshot(conn, later, run), "completed")
            origins = json.loads(run.call_args.args[1])["line_origins"]
            self.assertEqual(set(origins), {"group-a"})
            self.assertEqual(origins["group-a"]["invalidation"], "Close below 99")
            self.assertEqual(origins["group-a"]["proposed_at_candle_close_utc"], "2026-11-27T19:30:00+00:00")

    def test_half_hour_schedule_skips_intervening_candles_without_claiming_them(self):
        decision = Decision(decision="NO_ACTION", trade_id=None, reason="Range", details="Wait")
        run = Mock(return_value=("thread-a", decision.model_dump_json(), None))
        with closing(journal_connection(Path(":memory:"))) as conn:
            for minute in (0, 15, 30, 45):
                data = snapshot()
                data["closed_m15"]["close_time"] = f"2026-11-27T19:{minute:02d}:00+00:00"
                expected = "outside_schedule" if minute in (15, 45) else "completed"
                self.assertEqual(process_snapshot(conn, data, run, interval_minutes=30), expected)
            self.assertEqual(run.call_count, 2)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM agent_runs").fetchone()[0], 2)

    def test_wait_then_claim_and_remember_after_restart(self):
        decision = Decision(decision="NO_ACTION", trade_id=None, reason="Range", details="Wait for the next close")
        run = Mock(return_value=("thread-a", decision.model_dump_json(), None))
        with TemporaryDirectory() as directory:
            journal = Path(directory) / "runs.sqlite3"
            with closing(journal_connection(journal)) as conn:
                self.assertEqual(process_snapshot(conn, snapshot(ready=False), run), "waiting")
                run.assert_not_called()
                self.assertEqual(process_snapshot(conn, snapshot(), run), "completed")
            with closing(journal_connection(journal)) as conn:
                self.assertEqual(process_snapshot(conn, snapshot(), run), "already_seen")
                run.assert_called_once()
                self.assertEqual(run.call_args.args[0], "line-reaction-operator")
                saved = conn.execute("SELECT * FROM agent_runs").fetchone()
                self.assertEqual(saved["thread_id"], "thread-a")
                self.assertEqual(Decision.model_validate_json(saved["decision_json"]), decision)

    def test_count_mismatch_and_stale_candle_block_analysis(self):
        run = Mock()
        with closing(journal_connection(Path(":memory:"))) as conn:
            self.assertEqual(process_snapshot(conn, snapshot(filled=1), run), "waiting")
            self.assertEqual(conn.execute("SELECT error FROM agent_runs").fetchone()[0],
                             "broker_counts_disagree_with_persisted_trades")
            self.assertEqual(process_snapshot(conn, snapshot(ready=False, candle_status="stale"), run), "skipped")
            self.assertEqual(process_snapshot(conn, snapshot(), run), "already_seen")
        run.assert_not_called()

    def test_reject_partial_proposal_after_worker_completed_partial(self):
        trade = {"id": "trade-a", "status": "filled", "playbook": "line_reaction_v1", "partial": {"done": True}}
        decision = Decision(decision="PROPOSE_PARTIAL", trade_id="trade-a", reason="Momentum slowed", details="Reduce")
        run = Mock(return_value=("thread-b", decision.model_dump_json(), None))
        with closing(journal_connection(Path(":memory:"))) as conn:
            self.assertEqual(process_snapshot(conn, snapshot(trades=[trade], filled=1), run), "failed")
            self.assertEqual(run.call_args.args[0], "trade-manager")
            saved = conn.execute("SELECT * FROM agent_runs").fetchone()
            self.assertEqual(saved["thread_id"], "thread-b")
            self.assertEqual(saved["error"], "partial_proposal_conflicts_with_stored_state")

    def test_read_thread_id_from_json_events_after_timeout(self):
        self.assertEqual(thread_from_output(b'{"type":"thread.started","thread_id":"thread-c"}\n{'),
                         "thread-c")
