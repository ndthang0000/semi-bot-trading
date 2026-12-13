import json
import unittest
from collections import Counter
from datetime import datetime

from pydantic import ValidationError

from scripts.market_analyst_cases import DOC, HOUR, KINDS, load, select, snapshot
from semi_bot_trading.market_analyst.schemas import Briefing


def fixture(name):
    return json.loads((DOC / f"{name}.json").read_text(encoding="utf8"))


class BriefingTests(unittest.TestCase):
    def test_examples_match_markdown(self):
        for name in ("conflict", "blocked", "range"):
            report = Briefing.model_validate(fixture(name))
            body = (DOC / f"{name}.md").read_text(encoding="utf8")
            for text in (report.summary, report.change, report.wait_for, report.reconsider_if):
                self.assertIn(text, body)
            for price in report.levels.values():
                self.assertIn(f"{price:g}", body)
            self.assertEqual(bool(report.scenarios), name == "conflict")

    def test_reject_bad_contracts(self):
        for patch in [
            {"symbol": "OTHER"}, {"arm": True}, {"summary": "  "},
            {"generated_at_utc": "2026-12-10T07:00:00Z"},
            {"as_of_utc": "2026-12-10T07:30:00"},
            {"priority_zone_ids": ["unknown"]}, {"data_status": "blocked"},
            {"missing": []}, {"levels": {}}, {"evidence": {}},
            {"zones": fixture("conflict")["zones"] * 6},
            {"scenarios": fixture("conflict")["scenarios"] * 4},
        ]:
            with self.subTest(patch=patch), self.assertRaises(ValidationError):
                Briefing.model_validate(fixture("conflict") | patch)

    def test_fibonacci_levels_and_zone_limit(self):
        raw = fixture("conflict")
        fib = Briefing.model_validate(raw).fibonacci
        self.assertAlmostEqual(fib.price(0.618), 3330.56)
        self.assertEqual(fib.model_copy(update={"start": 3380, "end": 3300}).price(0.382), 3330.56)
        with self.assertRaises(ValidationError):
            Briefing.model_validate(raw | {"fibonacci": None})
        with self.assertRaises(ValidationError):
            Briefing.model_validate(raw | {"zones": raw["zones"] + [dict(raw["zones"][0], id="Z9")]})
        raw["zones"][0]["fib_ratio"] = 0.382
        with self.assertRaises(ValidationError):
            Briefing.model_validate(raw)

    def test_invalid_conditions(self):
        for key, value in [
            ("expires_at_utc", "2026-12-10T07:32:00Z"),
            ("confirm", {"tf": "M15", "op": "close_above", "ref": "Z1"}),
            ("invalidate", fixture("conflict")["scenarios"][0]["confirm"]),
        ]:
            raw = fixture("conflict")
            raw["scenarios"][0][key] = value
            with self.subTest(key=key), self.assertRaises(ValidationError):
                Briefing.model_validate(raw)

    def test_ready_no_opportunity(self):
        raw = fixture("blocked") | {"data_status": "ready", "missing": [],
                                    "summary": "Không có vùng đủ bằng chứng."}
        self.assertFalse(Briefing.model_validate(raw).zones)


class HistoricalCasesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = fixture("cases")
        cls.h1, cls.m15 = load("H1"), load("M15")

    def test_frozen_selection(self):
        self.assertEqual(select(self.h1, self.m15), self.cases)
        self.assertEqual([c["split"] for c in self.cases], ["dev"] * 16 + ["holdout"] * 8)
        self.assertEqual(Counter(c["kind"] for c in self.cases), {k: 4 for k in KINDS})
        for a, b in zip(self.cases, self.cases[1:]):
            self.assertLess(a["review_end_utc"], b["as_of_utc"])

    def test_cutoffs_and_blind_payload(self):
        for case in self.cases:
            chart = snapshot(case, self.h1, self.m15)
            self.assertEqual(set(chart), {"id", "cutoff", "H1", "M15"})
            cutoff = datetime.fromisoformat(chart["cutoff"])
            for tf, step in (("H1", HOUR), ("M15", HOUR / 4)):
                self.assertEqual(len(chart[tf]), 48)
                for row in chart[tf]:
                    self.assertLessEqual(datetime.fromisoformat(row[0]) + step, cutoff)
                    self.assertGreater(min(row[1:]), 3000)

    def test_future_change_does_not_affect_chart(self):
        case = self.cases[0]
        end = datetime.fromisoformat(case["as_of_utc"])
        extra = {end: (99999,) * 4}
        self.assertEqual(snapshot(case, self.h1, self.m15),
                         snapshot(case, self.h1 | extra, self.m15 | extra))
