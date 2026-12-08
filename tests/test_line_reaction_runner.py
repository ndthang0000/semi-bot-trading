from contextlib import closing
import json
from pathlib import Path
import unittest

from unittest.mock import Mock

import httpx

from semi_bot_trading.line_reaction_agent_models import LineOperatorDecision
from semi_bot_trading.line_reaction_runner import (
    Decision, arm_demo_lines, journal_connection, process_snapshot, thread_from_output,
)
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


def line_decision(data, *, proposals=(), existing_lines=()):
    return json.dumps({
        "skill_version": "0.6", "candle_close_utc": data["closed_m15"]["close_time"],
        "decision": "PROPOSE_LINES" if proposals else "NO_ACTION", "reason": "Review",
        "existing_lines": list(existing_lines), "proposals": list(proposals), "zone_review": [],
    })


class LineReactionRunnerTest(unittest.TestCase):
    def test_next_snapshot_includes_original_thesis_for_the_matching_armed_group(self):
        proposal = {
            "direction": "long", "price": 100, "zone": "99-101",
            "evidence": "Prior swing", "invalidation": "Close below 99", "expires_in_minutes": 120,
            "config": {
                "recovery_mode": "session_price", "recovery_price": None, "recovery_price_by_session": None,
                "recovery_ratio": None, "body_period": None, "stop_buffer_atr": 0.1, "max_stop_h1_atr": 1,
                "min_stop_h1_atr": 0.618, "limit_offset": 0, "limit_ttl_minutes": 60, "risk_reward": 1.5,
                "target_mode": "fixed_rr", "trade_sessions": ["london"],
            },
        }
        run = Mock(return_value=("thread-a", line_decision(snapshot(), proposals=[proposal]), None))
        api = Mock()
        api.post.return_value = httpx.Response(200, json={"id": "group-a"})

        def submit(data: dict, review: LineOperatorDecision) -> list[dict]:
            return arm_demo_lines(api, "/demo/arm", data, review)

        with closing(journal_connection(Path(":memory:"))) as conn:
            data = snapshot()
            self.assertEqual(process_snapshot(conn, data, run, submit), "completed")
            payload = api.post.call_args.kwargs["json"]
            self.assertEqual(payload["direction"], "long")
            self.assertEqual(payload["candle_close_utc"], data["closed_m15"]["close_time"])
            self.assertEqual(payload["config"]["recovery_price_by_session"]["london"], 7)
            self.assertEqual(payload["config"]["trade_sessions"], ["london"])
            native = conn.execute("SELECT decision_json FROM agent_runs").fetchone()[0]
            self.assertEqual(json.loads(native)["proposals"][0], proposal)
            later = snapshot()
            later["closed_m15"]["close_time"] = "2026-11-27T20:00:00+00:00"
            later["lines"] = [{"id": "member-a", "client_group_id": "group-a"},
                              {"id": "member-b", "client_group_id": "group-b"}]
            run.return_value = ("thread-b", line_decision(later), None)
            self.assertEqual(process_snapshot(conn, later, run), "completed")
            origins = json.loads(run.call_args.args[1])["line_origins"]
            self.assertEqual(set(origins), {"group-a"})
            self.assertEqual(origins["group-a"]["invalidation"], "Close below 99")
            self.assertEqual(origins["group-a"]["proposed_at_candle_close_utc"], "2026-11-27T19:30:00+00:00")

            later["closed_m15"]["close_time"] = "2026-11-27T20:30:00+00:00"
            later["lines_truncated"] = True
            run.return_value = ("thread-c", line_decision(later, proposals=[proposal]), None)
            self.assertEqual(process_snapshot(conn, later, run, submit), "failed")
            self.assertEqual(api.post.call_count, 1)

    def test_legacy_journal_still_supplies_line_origin(self):
        proposal = {"direction": "long", "price": 100, "zone": "99-101",
                    "evidence": "Prior swing", "invalidation": "Close below 99"}
        old_decision = {"details": json.dumps({"proposals": [proposal]}), "demo_line_results": [
            {"ok": True, "direction": "long", "price": 100, "result": "group-a"}
        ]}
        data = snapshot()
        data["lines"] = [{"id": "member-a", "client_group_id": "group-a"}]
        run = Mock(return_value=("thread-b", line_decision(data), None))
        with closing(journal_connection(Path(":memory:"))) as conn:
            conn.execute(
                "INSERT INTO agent_runs (account,symbol,candle_close_utc,status,skill,recorded_at,"
                "snapshot_json,decision_json) VALUES (?,?,?,?,?,?,?,?)",
                ("Demo", "XAUUSD", "2026-11-27T19:00:00+00:00", "completed", "line-reaction-operator",
                 "2026-11-27T19:00:00+00:00", "{}", json.dumps(old_decision)),
            )
            self.assertEqual(process_snapshot(conn, data, run), "completed")
            supplied = json.loads(run.call_args.args[1])
            self.assertEqual(supplied["line_origins"]["group-a"]["evidence"], "Prior swing")

    def test_cancel_recommendation_is_discoverable_without_arming_new_lines(self):
        data = snapshot()
        data["lines"] = [{"id": "member-a", "direction": "long", "price": 100, "status": "armed"}]
        review = {**data["lines"][0], "action": "cancel", "evidence": "M15 closed below the invalidation level",
                  "proposed_price": None, "proposed_expires_at_utc": None}
        run = Mock(return_value=("thread-a", line_decision(data, existing_lines=[review]), None))
        apply = Mock()
        with closing(journal_connection(Path(":memory:"))) as conn:
            self.assertEqual(process_snapshot(conn, data, run, apply), "completed")
            stored = json.loads(conn.execute("SELECT decision_json FROM agent_runs").fetchone()[0])
            self.assertEqual(stored["decision"], "NO_ACTION")
            self.assertTrue(stored["has_line_adjustments"])
            self.assertEqual(stored["existing_lines"][0]["id"], "member-a")
        apply.assert_not_called()

    def test_unreviewed_active_line_rejects_result(self):
        data = snapshot()
        data["lines"] = [{"id": "member-a", "direction": "long", "price": 100, "status": "armed"}]
        run = Mock(return_value=("thread-a", line_decision(data), None))
        with closing(journal_connection(Path(":memory:"))) as conn:
            self.assertEqual(process_snapshot(conn, data, run), "failed")
            self.assertEqual(conn.execute("SELECT error FROM agent_runs").fetchone()[0],
                             "line_review_conflicts_with_snapshot")

    def test_half_hour_schedule_skips_intervening_candles_without_claiming_them(self):
        run = Mock(side_effect=lambda _, raw: ("thread-a", line_decision(json.loads(raw)), None))
        with closing(journal_connection(Path(":memory:"))) as conn:
            for minute in (0, 15, 30, 45):
                data = snapshot()
                data["closed_m15"]["close_time"] = f"2026-11-27T19:{minute:02d}:00+00:00"
                expected = "outside_schedule" if minute in (15, 45) else "completed"
                self.assertEqual(process_snapshot(conn, data, run, interval_minutes=30), expected)
            self.assertEqual(run.call_count, 2)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM agent_runs").fetchone()[0], 2)

    def test_wait_then_claim_and_remember_after_restart(self):
        decision = line_decision(snapshot())
        run = Mock(return_value=("thread-a", decision, None))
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
                self.assertEqual(json.loads(saved["decision_json"]), {**json.loads(decision), "has_line_adjustments": False})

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
