"""Local operating controls, additive schema and reproducible analysis versions."""

import hashlib
import json
from uuid import uuid4

from . import journal as j
from .controls import SWITCHES
from .snapshot import ROOT

TABLES = """
CREATE TABLE IF NOT EXISTS analyst_run_versions(
 run_id TEXT PRIMARY KEY REFERENCES runs(id), variant TEXT NOT NULL, manifest TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS analyst_incidents(
 id TEXT PRIMARY KEY, scope TEXT NOT NULL, reason TEXT NOT NULL, opened TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS analyst_resolutions(
 id TEXT PRIMARY KEY REFERENCES analyst_incidents, verified TEXT NOT NULL, closed TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS analyst_migrations(
 name TEXT PRIMARY KEY, applied TEXT NOT NULL);
"""
GROUPS = {
    "data": [
        "config/trading.toml",
        "config/market-analyst.toml",
        "snapshot",
        "../chart",
        "../context",
        "../structure",
        "../volume_profile",
        "../line_reaction_market_snapshot",
    ],
    "method": ["evidence", "zones", "tracker", "validation", "runner"],
    "schema": ["schemas"],
    "app": [
        "assessment",
        "controls",
        "dashboard",
        "evaluation",
        "journal",
        "operations",
        "render",
        "routes",
        "schedule",
        "worker",
        "../analyst_reader",
        "../api",
        "frontend/src/components/AnalystPanel.tsx",
        "frontend/src/api/analyst.ts",
    ],
}


def backup_status(now):
    from .snapshot import parse

    try:
        info = json.loads((ROOT / "var/analyst-backups/health.json").read_text("utf8"))
        return dict(
            checked=info["checked"],
            stale=(now - parse(info["checked"])).total_seconds() > 36 * 3600,
        )
    except (OSError, ValueError, KeyError, TypeError):
        return dict(checked=None, stale=True)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def manifest(variant):
    if variant not in ("v1", "v2"):
        raise ValueError("Unknown method")
    skill = ROOT / ".agents/skills/market-analyst/references"
    base = ROOT / "semi_bot_trading/market_analyst"
    parts = {
        k: [
            ROOT / name if "." in name.split("/")[-1] else base / (name + ".py")
            for name in names
        ]
        for k, names in GROUPS.items()
    }
    parts["prompt"] = (
        [skill / "v1.md", skill / "method.md"]
        if variant == "v1"
        else sorted((skill / "v2").glob("*"))
    )
    if variant == "v2":
        parts["method"].append(base / "skill_v2.py")
    files = {}
    for key, paths in parts.items():
        files[key] = {
            path.resolve().relative_to(ROOT).as_posix(): digest(path.read_bytes())
            for path in paths
        }
    versions = {k + "_version": digest(j.encode(v).encode()) for k, v in files.items()}
    versions["comparison"] = digest(
        j.encode({k: v for k, v in versions.items() if k != "app_version"}).encode()
    )
    return dict(variant=variant, files=files, versions=versions)


def pin(db, rid, slot=None):
    row = db.execute(
        "SELECT variant,manifest FROM analyst_run_versions WHERE run_id=?", (rid,)
    ).fetchone()
    if not row and slot:
        row = db.execute(
            """SELECT variant,manifest FROM analyst_run_versions JOIN analyst_attempts USING(run_id)
            WHERE slot=? LIMIT 1""",
            (slot,),
        ).fetchone()
    if row:
        variant, raw = row
    else:
        try:
            config = json.loads(SWITCHES.read_text(encoding="utf8"))
        except (ValueError, OSError):
            config = {}
        variant = config.get("analyst_version", "v1")
        if (
            j.ENV == "LIVE"
            and variant == "v2"
            and (not slot or config.get("v2_slot") not in (slot, "*"))
        ):
            variant = "v1"
        raw = j.encode(manifest(variant))
    db.execute(
        "INSERT OR IGNORE INTO analyst_run_versions VALUES(?,?,?)", (rid, variant, raw)
    )
    return json.loads(raw)


def migrate(db):
    db.execute("""INSERT OR IGNORE INTO analyst_incidents
        SELECT 'score-'||hex(reader)||'-'||hex(sample)||'-'||hex(variant),'publication','legacy critical score',created
        FROM analyst_scores WHERE critical=1""")
    db.execute("INSERT OR IGNORE INTO analyst_migrations VALUES('9',?)", (j.now(),))


def open_incident(db, reason, scope="publication"):
    if not reason.strip() or scope not in ("publication", "data"):
        raise ValueError("Missing incident scope or reason")
    key = uuid4().hex
    db.execute(
        "INSERT INTO analyst_incidents VALUES(?,?,?,?)", (key, scope, reason, j.now())
    )
    return key


def resolve(db, key, verification):
    if (
        len(verification.strip()) < 12
        or not db.execute(
            "SELECT 1 FROM analyst_incidents WHERE id=?", (key,)
        ).fetchone()
    ):
        raise ValueError("Require open incident and documented verification")
    if (
        db.execute("PRAGMA integrity_check").fetchone()[0] != "ok"
        or db.execute("PRAGMA foreign_key_check").fetchone()
    ):
        raise ValueError("Integrity check failed")
    db.execute(
        "INSERT INTO analyst_resolutions VALUES(?,?,?)", (key, verification, j.now())
    )
