"""Authenticated DEV API. Only the local worker can invoke Codex."""
import asyncio
import json
import logging
import re
import sqlite3
import subprocess
import sys
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager, closing
from datetime import UTC, datetime
from threading import Lock
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import AwareDatetime, Field

from . import journal as j
from .controls import flags, halted
from .schemas import Contract
from .tracker import ACTIVE
from .snapshot import STEP, parse, read_bars

Source = Literal["mt5:XAUUSDm", "mt5:XAUUSDc"]
Mode = Literal["current", "replay"]


class RunRequest(Contract):
    source: Literal["mt5:XAUUSDm"] = "mt5:XAUUSDm"
    as_of: AwareDatetime | None = None


class Score(Contract):
    sample: str = Field(pattern="^(X(1[7-9]|2[0-4])|[a-f0-9]{32})$")
    position: int | None = Field(default=None, ge=1, le=3, strict=True)
    points: list[Annotated[int,Field(strict=True,ge=1,le=5)]] = Field(min_length=5,max_length=5)
    seconds: int = Field(strict=True,ge=1,le=86400)
    critical: bool = Field(default=False,strict=True)
    comment: str = Field(default="",max_length=1000)


class View(Contract):
    zone_id: str = Field(min_length=1,max_length=96)


class Feedback(Contract):
    briefing_id: str = Field(pattern="^[a-f0-9]{32}$")
    rating: Literal["useful","unclear","incorrect","missing_zone","too_many_zones","wrong_context"]
    note: str = Field(default="",max_length=1000)


def poll():
    if not j.DB.exists() or not flags()["module"]:
        return
    with j.connect() as db:
        if halted(db):
            return
        jobs = db.execute("SELECT 1 FROM runs WHERE status IN ('queued','running')").fetchone()
        active = db.execute("SELECT 1 FROM scenarios WHERE state IN (?,?,?,?,'pending_data')",ACTIVE).fetchone()
    if jobs or active:
        subprocess.run([sys.executable,"-m","semi_bot_trading.market_analyst.worker"],
                       cwd=j.ROOT, check=True, timeout=300)


@asynccontextmanager
async def service(enabled):
    async def loop():
        while True:
            try:
                await asyncio.to_thread(poll)
            except Exception:
                logging.exception("DEV analyst worker failed")
            await asyncio.sleep(15)

    task = asyncio.create_task(loop()) if enabled else None
    try:
        yield
    finally:
        if task:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


def one(db, query, args):
    row = db.execute(query,args).fetchone()
    if not row:
        raise HTTPException(404,"Unknown analyst record")
    return dict(row)


def source_bars(db, rid, item):
    """Resolve only known evidence timestamps. Never substitute another timeframe or feed."""
    row = db.execute("SELECT data FROM snapshots WHERE run_id=?", (rid,)).fetchone()
    if not row:
        return {}
    snapshot = json.loads(row[0])
    saved = db.execute("SELECT payload FROM analyst_exports WHERE run_id=?",(rid,)).fetchone()
    if saved:
        snapshot["packet"] = json.loads(saved[0])["packet"]
    if "legacy_packet" in snapshot and j.FEED.exists():
        try:
            with closing(sqlite3.connect(j.FEED.as_uri()+"?mode=ro", uri=True)) as feed:
                feed.row_factory = sqlite3.Row
                feed.execute("BEGIN")
                # This read-only connection belongs only to one historical report.
                # Never join archived quotes into the Standard chart or replay.
                if item["source"] == "mt5:XAUUSDc" and feed.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='xau_legacy_archive'"
                ).fetchone():
                    feed.execute("""CREATE TEMP VIEW candles AS SELECT * FROM main.xau_legacy_archive
                                    WHERE source='mt5:XAUUSDc'""")
                return match_bars(snapshot, item, feed)
        except (sqlite3.Error, ValueError):
            logging.warning("Archived candles unavailable for %s", rid)
            return {}
    return match_bars(snapshot, item)


def match_bars(snapshot, item, feed=None):
    result = {}
    cutoff = parse(item["as_of"])
    packet = snapshot.get("packet") or snapshot.get("legacy_packet",{})
    for ref, text in item["briefing"]["evidence"].items():
        label, _, stamp = text.rpartition(" · ")
        match = re.search(r"\b(M15|H1|H4|D1)\b", label)
        if not match or not stamp:
            continue
        tf = match.group()
        swing = re.fullmatch(r"(\w+) Swing ([BE]) = ([0-9.]+)",label)
        if swing:
            field = "high" if swing[2]=="B" else "low"
            price = float(swing[3])
            meta = packet.get("pivots",{}).get(ref)
            if meta:
                stamp = meta["pivot_time"]
            else:
                anchors = packet.get("legs",{}).get(tf,{}).get("anchors",[])
                if not anchors:
                    anchors = snapshot.get("frames",{}).get(tf,{}).get("zigzag",[])[-2:]
                stamp = next((a["time"] for a in anchors if a["side"]==field
                              and abs(a["price"]-price)<0.00051),None)
            # Correct the read model only. Keep the signed-off JSON untouched.
            item["briefing"]["evidence"][ref] = label
            if not stamp:
                continue
        try:
            start = parse(stamp)
        except ValueError:
            continue
        if not start.tzinfo or start+STEP[tf] > cutoff:
            continue
        bars = snapshot.get("frames",{}).get(tf,{}).get("candles",[])
        origin = "snapshot"
        if feed is not None:
            origin = "archive"
            bars = read_bars(feed,item["briefing"]["symbol"],item["source"],tf,start+STEP[tf],1)
        bar = next((b for b in bars if parse(b["open_time"]) == start),None)
        if swing and (not bar or abs(bar[field]-price)>0.00051):
            continue
        if bar:
            if swing:
                item["briefing"]["evidence"][ref] = label+" · "+stamp
            result[ref] = dict(tf=tf, origin=origin, **{k:bar[k] for k in ("open_time","open","high","low","close")})
    return result


def detail(db, rid):
    item = one(db,"""SELECT b.*,r.source,r.as_of,r.mode FROM briefings b JOIN runs r USING(id)
                     WHERE id=?""",(rid,))
    item["briefing"] = json.loads(item.pop("data"))
    item["source_bars"] = source_bars(db,rid,item)
    for zone in item["briefing"]["zones"]:
        if " Swing " in zone["reason"]:
            zone["reason"] = item["briefing"]["evidence"][zone["evidence_ids"][0]]
    item["changes"] = json.loads(item["changes"])
    item["tracking"] = [dict(r) for r in db.execute("SELECT * FROM scenarios WHERE briefing_id=?",(rid,))]
    from .dashboard import enrich
    enrich(db,item)
    return item


def install(app, auth, path=j.DB):
    history = defaultdict(deque)
    lock = Lock()

    def limit(request: Request, user: str = Depends(auth)):
        if not flags()["module"]:
            raise HTTPException(503,"DEV analyst disabled")
        write = request.method == "POST"
        with lock:
            q = history[user,write]
            t = time.monotonic()
            while q and q[0] <= t-60:
                q.popleft()
            if len(q) >= (10 if write else 120):
                raise HTTPException(429,"Too many analyst requests")
            q.append(t)

    api = APIRouter(prefix="/api/market-analyst", dependencies=[Depends(limit)])

    @api.get("/evaluation")
    def progress(user: str=Depends(auth)):
        from .assessment import summary
        with j.connect(path) as db:
            return summary(db,user,datetime.now(UTC))

    @api.get("/evaluation/blind")
    def read_blind(user: str=Depends(auth)):
        from .assessment import blind
        with j.connect(path) as db:
            return blind(db,user)

    @api.post("/evaluation/score",status_code=201)
    def score(body: Score,user: str=Depends(auth)):
        from .assessment import record
        if body.critical and not body.comment:
            raise HTTPException(422,"Describe the integrity issue")
        with j.connect(path,write=True) as db:
            try:
                record(db,user,body,datetime.now(UTC))
            except (ValueError,sqlite3.IntegrityError) as exc:
                raise HTTPException(409,"Score unavailable or already recorded") from exc
        return {"saved":True}

    @api.post("/briefings/{rid}/views",status_code=201)
    def view(rid: str,body: View,user: str=Depends(auth)):
        with j.connect(path,write=True) as db:
            row = one(db,"SELECT data FROM briefings WHERE id=?",(rid,))
            if not any(z["id"]==body.zone_id for z in json.loads(row["data"])["zones"]):
                raise HTTPException(404,"Unknown zone")
            db.execute("INSERT INTO analyst_views VALUES(?,?,?,?)",(rid,body.zone_id,user,j.now()))
        return {"saved":True}

    @api.get("/health")
    def analyst_health(source: Source="mt5:XAUUSDm"):
        from .schedule import health
        with j.connect(path) as db:
            return health(db,source,datetime.now(UTC))

    @api.post("/runs", status_code=202)
    def submit(body: RunRequest):
        t = datetime.now(UTC)
        mode = "replay" if body.as_of else "current"
        cutoff = body.as_of or t.replace(minute=t.minute//15*15,second=0,microsecond=0)
        with j.connect(path,write=True) as db:
            if halted(db):
                raise HTTPException(409,"Integrity review required")
            try:
                run = j.enqueue(db,body.source,cutoff,mode)
            except ValueError as exc:
                raise HTTPException(422,str(exc)) from exc
            if run["status"] == "queued" and db.execute(
                "SELECT count(*) FROM runs WHERE status='queued'").fetchone()[0] > 3:
                raise HTTPException(429,"Analyst queue full")
            return {k:run[k] for k in ("id","status","mode","as_of","source")}

    @api.get("/runs/{rid}")
    def read_run(rid: str):
        with j.connect(path) as db:
            row = one(db,"SELECT * FROM runs WHERE id=?",(rid,))
            row["metadata"] = json.loads(row["metadata"] or "{}")
            export = db.execute("SELECT error FROM analyst_exports WHERE run_id=?",(rid,)).fetchone()
            row["export_error"] = export[0] if export else None
            return row

    @api.get("/latest")
    def latest(source: Source="mt5:XAUUSDm",mode: Mode="current"):
        with j.connect(path) as db:
            key = source,mode
            row = db.execute("""SELECT id FROM runs WHERE source=? AND mode=? AND status='published'
                               ORDER BY as_of DESC LIMIT 1""",key).fetchone()
            def last(extra):
                result = db.execute("""SELECT id,as_of,status,error,created,finished FROM runs
                    WHERE source=? AND mode=? """ + extra + " ORDER BY created DESC LIMIT 1",key).fetchone()
                return dict(result) if result else None
            return dict(report=detail(db,row[0]) if row else None,last_run=last(""),
                        last_failure=last("AND status='failed'"))

    @api.get("/briefings")
    def listing(source: Source="mt5:XAUUSDm", mode: Mode="current",
                limit: int=Query(20,ge=1,le=100),offset: int=Query(0,ge=0)):
        with j.connect(path) as db:
            return [dict(r) for r in db.execute("""SELECT id,source,as_of,mode,published,previous_id
                FROM runs JOIN briefings USING(id) WHERE source=? AND mode=? ORDER BY as_of DESC
                LIMIT ? OFFSET ?""",(source,mode,limit,offset))]

    @api.get("/briefings/{rid}")
    def report(rid: str):
        with j.connect(path) as db:
            return detail(db,rid)

    @api.get("/scenarios/{sid}/events")
    def events(sid: str):
        with j.connect(path) as db:
            row = one(db,"SELECT * FROM scenarios WHERE id=?",(sid,))
            row["events"] = [dict(at=r["at"],kind=r["kind"],details=json.loads(r["details"]))
                             for r in db.execute("""SELECT * FROM scenario_events WHERE scenario_id=?
                                                  ORDER BY at,rowid""",(sid,))]
            return row

    @api.post("/feedback",status_code=201)
    def feedback(body: Feedback, user: str=Depends(auth)):
        with j.connect(path,write=True) as db:
            one(db,"SELECT id FROM briefings WHERE id=?",(body.briefing_id,))
            fid = uuid4().hex
            db.execute("INSERT INTO feedback VALUES(?,?,?,?,?,?)",
                       (fid,body.briefing_id,user,body.rating,body.note,j.now()))
            return {"id":fid}

    app.include_router(api)
