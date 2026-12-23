"""Machine-local Analyst switches. New installations default to off."""
import json
from .snapshot import ROOT

SWITCHES = ROOT/"var/market-analyst-features.json"


def environment(root):
    name = root.name.lower()
    if name == "semi-bot-trading":
        return "LIVE"
    if name.endswith("-dev"):
        return "DEV"
    return None


def flags():
    try:
        raw = json.loads(SWITCHES.read_text(encoding="utf8"))
    except (OSError,ValueError):
        raw = {}
    env = environment(ROOT)
    enabled = bool(env and isinstance(raw, dict) and raw.get("module") is True)
    return dict(module=enabled, overlay=enabled and raw.get("overlay") is True,
                schedule=enabled and env == "LIVE" and raw.get("schedule") is True,
                multi_agent=enabled and env == "DEV" and raw.get("multi_agent") is True)


def halted(db):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='analyst_resolutions'").fetchone():
        return bool(db.execute("SELECT 1 FROM analyst_scores WHERE critical=1 LIMIT 1").fetchone())
    return bool(db.execute("""SELECT 1 FROM analyst_incidents i WHERE NOT EXISTS (
        SELECT 1 FROM analyst_resolutions r WHERE r.id=i.id)
        UNION ALL SELECT 1 FROM analyst_scores s WHERE critical=1 AND NOT EXISTS (
        SELECT 1 FROM analyst_resolutions r WHERE r.id='score-'||hex(s.reader)||'-'||hex(s.sample)||'-'||hex(s.variant)) LIMIT 1""").fetchone())

