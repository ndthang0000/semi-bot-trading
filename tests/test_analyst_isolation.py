import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

from semi_bot_trading.market_analyst import controls, journal, schedule


class IsolationTests(unittest.TestCase):
    def test_exclusive_switches(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / "flags.json"
            config.write_text('{"module":true,"schedule":true,"multi_agent":true}')
            for name, expected in (("semi-bot-trading-dev", (False, True)),
                                   ("semi-bot-trading", (True, False)),
                                   ("unknown", (False, False))):
                with patch.object(controls, "ROOT", Path(name)), patch.object(controls, "SWITCHES", config):
                    flags = controls.flags()
                    self.assertEqual((flags["schedule"], flags["multi_agent"]), expected)

    def test_dev_tick_inert_even_with_schedule_switch(self):
        with patch.object(journal, "ENV", "DEV"), patch.object(controls, "flags", return_value={"schedule": True}), \
                patch.object(schedule, "calendar") as calendar:
            schedule.tick(datetime.now(UTC))
            calendar.assert_not_called()

    def test_live_tick_requires_existing_database(self):
        with tempfile.TemporaryDirectory() as directory:
            missing = Path(directory) / "missing.sqlite3"
            with patch.object(journal, "ENV", "LIVE"), patch.object(journal, "DB", missing), \
                    patch.object(controls, "flags", return_value={"schedule": True}):
                with self.assertRaisesRegex(RuntimeError, "Missing LIVE journal"):
                    schedule.tick(datetime.now(UTC))
                self.assertFalse(missing.exists())

    def test_local_paths(self):
        self.assertEqual(journal.FEED.parent, journal.DB.parent)
        self.assertEqual(journal.DB.parent, journal.ROOT / "var")
        if journal.ENV:
            self.assertEqual(journal.DB.name, f"market-analyst-{journal.ENV.lower()}.sqlite3")

    def test_history_import_is_local_verified_and_one_way(self):
        from scripts.analyst_phase83 import migrate
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, target = root / "dev.sqlite3", root / "live.sqlite3"
            artifacts, output = root / "market-analyst-briefings", root / "published"
            artifacts.mkdir()
            (artifacts / "report.md").write_text("original")
            with journal.connect(source, write=True) as db:
                db.execute("INSERT INTO runs(id,status,mode) VALUES('a','published','replay')")
                db.execute("INSERT INTO briefings(id,data) VALUES('a','{}')")
                db.execute("INSERT INTO analyst_study VALUES(1,'old','start','{}')")
            result = migrate(source, target, output, "new", {})
            self.assertEqual(result["tables"]["briefings"], 1)
            (artifacts / "report.md").write_text("changed")
            self.assertEqual((output / "report.md").read_text(), "original")
            with journal.connect(source) as dev, journal.connect(target) as live:
                self.assertEqual(dev.execute("SELECT version FROM analyst_study").fetchone()[0], "old")
                self.assertEqual(live.execute("SELECT version FROM analyst_study").fetchone()[0], "new")
                self.assertEqual(live.execute("SELECT id FROM briefings").fetchone()[0], "a")
            with self.assertRaises(FileExistsError):
                migrate(source, target, output, "next", {})
