"""Transactional local journal. No write connection to trading.sqlite3."""
import hashlib
import json
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from .schemas import Briefing
from .snapshot import ROOT, parse

from .controls import environment

ENV = environment(ROOT)
DB = ROOT / "var" / ("market-analyst-live.sqlite3" if ENV == "LIVE" else "market-analyst-dev.sqlite3")
FEED = ROOT / "var/trading.sqlite3"
DDL = """
CREATE TABLE IF NOT EXISTS runs(
 id TEXT PRIMARY KEY, source TEXT, as_of TEXT, mode TEXT, status TEXT,
 created TEXT, started TEXT, finished TEXT, error TEXT, metadata TEXT, artifact TEXT);
CREATE UNIQUE INDEX IF NOT EXISTS once_per_cutoff ON runs(source,as_of,mode)
 WHERE status IN ('queued','running','published');
CREATE TABLE IF NOT EXISTS snapshots(run_id TEXT PRIMARY KEY REFERENCES runs, hash TEXT, data TEXT);
CREATE TABLE IF NOT EXISTS briefings(id TEXT PRIMARY KEY REFERENCES runs, previous_id TEXT REFERENCES briefings,
 published TEXT, changes TEXT, data TEXT);
CREATE TABLE IF NOT EXISTS evidence(briefing_id TEXT REFERENCES briefings, ref TEXT, content TEXT,
 PRIMARY KEY(briefing_id,ref));
CREATE TABLE IF NOT EXISTS scenarios(id TEXT PRIMARY KEY, briefing_id TEXT REFERENCES briefings,
 parent TEXT REFERENCES scenarios, root TEXT, version INTEGER, state TEXT, checkpoint TEXT, gap INTEGER);
CREATE TABLE IF NOT EXISTS scenario_events(scenario_id TEXT REFERENCES scenarios, at TEXT,
 kind TEXT, details TEXT, PRIMARY KEY(scenario_id,at,kind));
CREATE TABLE IF NOT EXISTS analyst_excursions(
 scenario_id TEXT PRIMARY KEY REFERENCES scenarios, mfe REAL, mae REAL);
CREATE TABLE IF NOT EXISTS feedback(id TEXT PRIMARY KEY, briefing_id TEXT REFERENCES briefings,
 username TEXT, rating TEXT, note TEXT, created TEXT);
CREATE TABLE IF NOT EXISTS analyst_slots(
 slot TEXT PRIMARY KEY, due TEXT, state TEXT, reason TEXT, attempts INTEGER DEFAULT 0,
 run_id TEXT REFERENCES runs, updated TEXT);
CREATE TABLE IF NOT EXISTS analyst_attempts(
 run_id TEXT PRIMARY KEY REFERENCES runs, slot TEXT REFERENCES analyst_slots);
CREATE TABLE IF NOT EXISTS analyst_maps(
 run_id TEXT PRIMARY KEY REFERENCES runs, zones TEXT);
CREATE TABLE IF NOT EXISTS analyst_exports(
 run_id TEXT PRIMARY KEY REFERENCES briefings, payload TEXT NOT NULL, error TEXT);
CREATE TABLE IF NOT EXISTS analyst_previous_observations(
 id TEXT PRIMARY KEY REFERENCES briefings, as_of TEXT, version TEXT);
CREATE TABLE IF NOT EXISTS analyst_study(
 id INTEGER PRIMARY KEY CHECK(id=1), version TEXT, started TEXT, manifest TEXT);
CREATE TABLE IF NOT EXISTS analyst_cases(
 id TEXT PRIMARY KEY, snapshot_hash TEXT, packet TEXT, chart TEXT, ordering TEXT, baseline TEXT);
CREATE TABLE IF NOT EXISTS analyst_calls(
 id INTEGER PRIMARY KEY, sample TEXT REFERENCES analyst_cases, role TEXT, attempt INTEGER,
 status TEXT, started TEXT, finished TEXT, artifact TEXT, input_hash TEXT, model TEXT,
 usage TEXT, seconds REAL, error TEXT, answer TEXT, card TEXT, UNIQUE(sample,role,attempt));
CREATE TABLE IF NOT EXISTS analyst_scores(
 reader TEXT, sample TEXT, variant TEXT, points TEXT, seconds INTEGER, critical INTEGER,
 comment TEXT, created TEXT, PRIMARY KEY(reader,sample,variant));
CREATE TABLE IF NOT EXISTS analyst_views(
 briefing_id TEXT REFERENCES briefings, zone_id TEXT, reader TEXT, created TEXT);
"""


def now():
    return datetime.now(UTC).isoformat()


def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True)


@contextmanager
def connect(path=DB, *, write=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA foreign_keys=ON")
        from .operations import TABLES, migrate
        db.executescript(DDL+TABLES)
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        if write: migrate(db)
        yield db
        db.commit()
    finally:
        db.close()


def enqueue(db, source, cutoff, mode="replay"):
    if mode not in ("replay", "current") or source not in ("mt5:XAUUSDc", "mt5:XAUUSDm"):
        raise ValueError("unsupported DEV request")
    if cutoff.tzinfo is None or cutoff > datetime.now(UTC):
        raise ValueError("invalid cutoff")
    t = cutoff.astimezone(UTC)
    if t.minute % 15 or t.second or t.microsecond:
        raise ValueError("expected M15 close")
    key = source, t.isoformat(), mode
    db.execute("""INSERT OR IGNORE INTO runs(id,source,as_of,mode,status,created)
                  VALUES(?,?,?,?,'queued',?)""", (uuid4().hex, *key, now()))
    return db.execute("""SELECT * FROM runs WHERE source=? AND as_of=? AND mode=?
                       AND status IN ('queued','running','published')""", key).fetchone()


def recover(db):
    # A crashed invocation may already have consumed quota. Never retry it blindly.
    stale = (datetime.now(UTC) - timedelta(minutes=10)).isoformat()
    db.execute("""UPDATE runs SET status='failed',error='interrupted',finished=?
                  WHERE status='running' AND started<?""", (now(), stale))


def claim(db, rid=None, slot=None):
    recover(db)
    if db.execute("SELECT 1 FROM runs WHERE status='running'").fetchone():
        return None
    claimed = db.execute("""UPDATE runs SET status='running',started=? WHERE id=(
        SELECT id FROM runs WHERE status='queued' AND (? IS NULL OR id=?) ORDER BY created LIMIT 1)
        RETURNING *""", (now(), rid, rid)).fetchone()
    if claimed:
        from .operations import pin
        pin(db,claimed["id"],slot)
    return claimed


def geometry(b, s):
    z = next(z for z in b.zones if z.id == s.zone_id)
    return [z.low, z.high, s.activate.op, s.activate.tf, s.confirm.op, s.confirm.tf,
            b.levels[s.confirm.ref], s.invalidate.op, s.invalidate.tf, b.levels[s.invalidate.ref],
            [b.levels[k] for k in s.objective_ids], s.horizon_m15]


def structure(b):
    return {**{"zone/"+z.id: [z.low, z.high] for z in b.zones},
            **{"scenario/"+s.zone_id+"/"+s.confirm.op: geometry(b, s) for s in b.scenarios}}


def publish(db, rid, item, *, legacy=False):
    from .controls import halted
    if halted(db):
        raise RuntimeError("Integrity review required")
    run = db.execute("SELECT * FROM runs WHERE id=?", (rid,)).fetchone()
    if run["status"] == "published":
        return
    b = Briefing.model_validate(item["briefing"])
    if (run["status"] != "running" or b.data_status == "blocked" or item["source"] != run["source"]
            or b.as_of_utc != parse(run["as_of"]) or b.replay != (run["mode"] == "replay")):
        raise ValueError("report mismatch")
    at = b.generated_at_utc.isoformat() if legacy else now()
    if not b.replay and any(parse(at) >= s.expires_at_utc for s in b.scenarios):
        raise ValueError("expired before publication")
    prev = db.execute("""SELECT b.* FROM briefings b JOIN runs r USING(id)
        WHERE r.source=? AND r.mode=? AND r.as_of<? ORDER BY r.as_of DESC LIMIT 1""",
        (run["source"], run["mode"], run["as_of"])).fetchone()
    old = Briefing.model_validate_json(prev["data"]) if prev else None
    before, after = structure(old) if old else {}, structure(b)
    changes = {k: dict(before=before.get(k), after=after.get(k))
               for k in before.keys() | after.keys() if before.get(k) != after.get(k)}
    start = run["as_of"] if b.replay else at
    links = []
    for s in b.scenarios:
        if legacy or not b.replay:
            s.id = ("legacy-" + rid + "-" if legacy else "current-") + s.id
        prior = next((p for p in old.scenarios if p.zone_id == s.zone_id
                      and p.confirm.op == s.confirm.op and p.expires_at_utc > parse(start)), None) if old else None
        parent = db.execute("""SELECT * FROM scenarios WHERE id=? AND NOT EXISTS (
            SELECT 1 FROM scenario_events WHERE scenario_id=? AND at<=?
            AND kind IN ('completed','invalidated','expired','ambiguous','gap','gap_h1','pending_data'))""",
            (prior.id,prior.id,start)).fetchone() if prior else None
        s.parent_scenario_id = parent["id"] if parent else None
        s.scenario_version = parent["version"] + int(geometry(old, prior) != geometry(b, s)) if parent else 1
        links.append((s.id, rid, s.parent_scenario_id, parent["root"] if parent else s.id,
                      s.scenario_version, "waiting", start, 0))
    db.execute("INSERT INTO briefings VALUES(?,?,?,?,?)",
               (rid, prev["id"] if prev else None, at, encode(changes), b.model_dump_json()))
    db.executemany("INSERT INTO evidence VALUES(?,?,?)", [(rid,k,v) for k,v in b.evidence.items()])
    db.executemany("INSERT INTO scenarios VALUES(?,?,?,?,?,?,?,?)", links)
    db.executemany("INSERT INTO scenario_events VALUES(?,?,?,?)",
                   [(s.id, start, "waiting", "{}") for s in b.scenarios])
    meta = json.loads(run["metadata"] or "{}")
    meta.update({k: item.get(k) for k in ("usage","skill_hash","snapshot_hash","size","model_reported")})
    meta.update(schema=b.schema_version, model=item.get("model","codex-cli/default"), legacy=legacy)
    db.execute("UPDATE runs SET status='published',finished=?,metadata=? WHERE id=?", (at,encode(meta),rid))
    item["briefing"] = b.model_dump(mode="json")
    if "packet" in item and "analysis" in item:
        db.execute("INSERT INTO analyst_exports(run_id,payload) VALUES(?,?)",(rid,encode(item)))


def save_snapshot(db, rid, snap):
    run=db.execute("SELECT mode,source FROM runs WHERE id=?", (rid,)).fetchone()
    if run["mode"]=="current" and (snap.get("environment",ENV)!=ENV or snap.get("source",run["source"])!=run["source"]):
        raise ValueError("Unexpected feed or environment")
    config = (ROOT/"config/trading.toml").read_bytes()
    db.execute("INSERT INTO snapshots VALUES(?,?,?)", (rid,snap["data_hash"],encode(snap)))
    db.execute("UPDATE runs SET metadata=? WHERE id=?",
               (encode(dict(config_hash=hashlib.sha256(config).hexdigest(), snapshot_hash=snap["data_hash"],
                            environment=snap.get("environment",ENV), model="codex-cli/default", schema=2)),rid))
