"""Machine-local DEV switches. New installations default to off."""
import json
from .snapshot import ROOT

SWITCHES = ROOT/"var/market-analyst-features.json"


def flags():
    try:
        raw = json.loads(SWITCHES.read_text(encoding="utf8"))
    except (OSError,ValueError):
        raw = {}
    enabled = isinstance(raw,dict) and raw.get("module") is True and ROOT.name.lower().endswith("-dev")
    return {"module":enabled, **{k:enabled and raw.get(k) is True for k in ("schedule","overlay","multi_agent")}}


def halted(db):
    return bool(db.execute("SELECT 1 FROM analyst_scores WHERE critical=1 LIMIT 1").fetchone())

