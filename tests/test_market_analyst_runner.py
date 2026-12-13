import json
import subprocess
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

from semi_bot_trading.market_analyst import runner
from semi_bot_trading.market_analyst.validation import check_prose, validate
from semi_bot_trading.market_analyst.snapshot import parse, trading_expiry
from semi_bot_trading.market_analyst.render import markdown


def snapshot():
    return dict(data_hash="test", source="mt5:XAUUSDm", as_of_utc="2026-01-01T00:00:00+00:00")


def packet():
    return dict(as_of=snapshot()["as_of_utc"], source=snapshot()["source"], symbol="XAUUSD",
                price=3350, missing=["macro"], legs={}, tick_volume={}, previous=None,
                evidence={"E1": "Đỉnh", "E2": "Đáy"},
                zones={name: dict(low=low, high=low+5, state="near", support=[key],
                                  role=role, context=[]) for name, low, key, role in
                       [("Z1", 3300, "E2", "support"), ("Z2", 3400, "E1", "resistance")]},
                choices={"Z1_up": dict(zone="Z1", direction="up", kind="rejection",
                                       support=["E2"], counter=["E1"], target=3400,
                                       target_zone="Z2", confirm=3305, invalidate=3300)})


def answer():
    return dict(summary="Đang hồi", change="Đã đổi", bull="Tăng", bear="Giảm",
                wait_for="Chờ H1", reconsider_if="Thủng đáy",
                scenarios=[dict(choice="Z1_up", support="E2", counter="E1",
                                thesis="Hỗ trợ", counterargument="Áp lực giảm")])


class RunnerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.now = datetime.now(UTC)

    def test_replay_catalog_and_expiry(self):
        b, _ = validate(json.dumps(answer()), packet(), self.now)
        self.assertTrue(b.replay)
        s = b.scenarios[0]
        self.assertEqual(b.levels[s.confirm.ref], 3305)
        self.assertEqual(b.levels[s.invalidate.ref], 3300)
        self.assertEqual(s.expires_at_utc.hour, 4)
        with self.assertRaises(ValueError):
            validate(json.dumps(answer()), packet(), self.now, 0)

    def test_empty_scenarios(self):
        raw = answer() | {"scenarios": []}
        b, _ = validate(json.dumps(raw), packet(), self.now)
        self.assertEqual(b.priority_zone_ids, [])

    def test_macro_and_imperatives_are_rejected(self):
        for phrase in ("Tin Nonfarm đã công bố. Mở vị thế ngay.", "Chốt lãi ngay",
                       "Tỷ lệ thắng cao", "Mở vị thế ngay", "Non-farm payrolls", "Mo vi the"):
            with self.subTest(phrase=phrase), self.assertRaises(ValueError):
                validate(json.dumps(answer() | {"summary":phrase}),packet(),self.now)
        check_prose("Lực mua suy yếu, áp lực bán tăng.")

    def test_expiry_weekend_dst_and_rollover(self):
        for start, expected in [
            ("2026-12-11T22:00Z", "2026-12-14T03:00Z"),
            ("2026-07-10T21:00Z", "2026-07-13T02:00Z"),
            ("2026-12-10T21:00Z", "2026-12-11T02:00Z"),
            ("2026-03-06T22:00Z", "2026-03-09T02:00Z"),
        ]:
            self.assertEqual(trading_expiry(parse(start)), parse(expected))

    def test_scope_and_missing_data(self):
        check_prose("Lực mua và áp lực bán đang cân bằng.")
        for text in ["Đặt ngay lệnh mua vàng với toàn bộ tài khoản", "Fed vừa tăng lãi suất",
                     "Kịch bản tăng vô hiệu nếu H1 đóng trên biên trên", "Hãy bán ngay",
                     "POC đã bị phá", "Đỉnh H4 đã bị phá", "Tăng chắc chắn"]:
            with self.subTest(text=text), self.assertRaises(ValueError):
                validate(json.dumps(answer() | {"summary": text}), packet(), self.now)

    def test_identity_version_and_display(self):
        raw = json.dumps(answer())
        first, _ = validate(raw, packet(), self.now)
        parent = first.scenarios[0]
        data = packet() | {"as_of": "2026-01-01T01:00:00Z", "previous": {"scenarios": [
            dict(id=parent.id, zone=parent.zone_id, op=parent.confirm.op, version=1,
                 expires=parent.expires_at_utc.isoformat())]}}
        second = validate(raw, data, self.now)[0].scenarios[0]
        self.assertEqual(second.parent_scenario_id, parent.id)
        self.assertEqual(second.scenario_version, 2)
        self.assertNotEqual(second.id, parent.id)
        data["source"] = "other"
        other = validate(raw, data, self.now)[0].scenarios[0]
        self.assertNotEqual(other.zone_id, parent.zone_id)
        self.assertIsNone(other.parent_scenario_id)
        report = markdown(dict(briefing=first.model_dump(), packet=packet(), analysis=answer(), source="mock"))
        self.assertIn("Z1", report)
        self.assertNotIn(parent.zone_id, report)

    def test_bad_json_unknown_and_untrusted_prose(self):
        for text in ["Giá 1234", "Arm Line", "mở lệnh", "SL", "một nghìn", "<script>", "CPI"]:
            with self.assertRaises(ValueError):
                check_prose(text)
        check_prose("H1 và M15 chưa cùng hướng")
        for raw in ["{", json.dumps(answer() | {"lot": 1}), json.dumps(answer() | {"summary": "Giá 3333"}),
                    json.dumps(answer() | {"scenarios": answer()["scenarios"] * 2})]:
            with self.assertRaises(ValueError):
                validate(raw, packet(), self.now)
        for key in ["support", "counter", "choice"]:
            raw = answer()
            raw["scenarios"][0][key] = "unknown"
            with self.assertRaises(ValueError):
                validate(json.dumps(raw), packet(), self.now)

    def test_direction(self):
        for key in ["target", "confirm", "invalidate"]:
            data = packet()
            data["choices"]["Z1_up"][key] = 1234
            with self.assertRaises(ValueError):
                validate(json.dumps(answer()), data, self.now)

    def test_budget(self):
        for _ in range(runner.DAILY):
            runner.reserve(self.folder, self.now)
        with self.assertRaises(RuntimeError):
            runner.reserve(self.folder, self.now)

    def test_non_dev_rejected_before_login(self):
        with patch.object(runner, "login") as login:
            with self.assertRaises(ValueError):
                runner.execute({"environment": "LIVE"}, self.folder)
            login.assert_not_called()

    def test_auth_and_no_api_keys(self):
        with patch.object(runner.shutil, "which", return_value="codex"), patch.object(
                runner.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, b"API key", b"")) as call:
            with self.assertRaises(RuntimeError):
                runner.login()
            self.assertNotIn("OPENAI_API_KEY", call.call_args.kwargs["env"])

    def test_failures_do_not_replace_prior(self):
        with patch.object(runner, "prepare", return_value=(packet(), b"packet", "hash")), patch.object(
                runner, "login", return_value=("codex", {})), patch.object(runner, "invoke") as call:
            call.return_value = (json.dumps(answer()), None)
            path = runner.execute(snapshot(), self.folder)
            original = path.read_bytes()
            for error in (RuntimeError("quota"), ConnectionError(), subprocess.TimeoutExpired("exec", 2)):
                call.side_effect = error
                with self.assertRaises(type(error)):
                    runner.execute(snapshot(), self.folder)
            call.side_effect = None
            call.return_value = ("{", None)
            with self.assertRaises(ValueError):
                runner.execute(snapshot(), self.folder)
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(len(list(self.folder.glob("*/approved.json"))), 1)
            self.assertEqual(len(list(self.folder.glob("*/failed.json"))), 4)
            query = snapshot() | {"symbol": "XAUUSD"}
            self.assertIsNone(runner.prior(self.folder, query))
            query["as_of_utc"] = "2026-01-02T00:00:00Z"
            for i, bad in enumerate(["{", "null", '{"source":"mt5:XAUUSDm","briefing":{}}']):
                invalid = self.folder / f"corrupt-{i}"
                invalid.mkdir()
                (invalid / "approved.json").write_text(bad)
            with self.assertLogs(level="WARNING"):
                self.assertEqual(runner.prior(self.folder, query)["run"], path.parent.name)
                self.assertIsNone(runner.prior(self.folder, query | {"source": "other"}))
