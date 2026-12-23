"""Authenticated LIVE reader for published reports in the local LIVE journal."""
import json
import sqlite3
from datetime import datetime, UTC
from uuid import uuid4
from .market_analyst import assessment, journal
from .market_analyst.routes import Score, View, Feedback
from contextlib import contextmanager, closing

from fastapi import APIRouter, Depends, HTTPException, Query

from .market_analyst.controls import halted
from .market_analyst.routes import Mode, Source, detail, one


def install(app, auth, path):
    api = APIRouter(prefix="/api/market-analyst", dependencies=[Depends(auth)])

    @contextmanager
    def reader():
        try:
            with closing(sqlite3.connect(path.as_uri()+"?mode=ro", uri=True, timeout=2)) as db:
                db.row_factory = sqlite3.Row
                db.execute("PRAGMA query_only=ON")
                db.execute("BEGIN")
                yield db
        except sqlite3.Error as exc:
            raise HTTPException(503, "Analyst journal unavailable") from exc

    @api.get("/evaluation")
    def status(user: str=Depends(auth)):
        with reader() as db:
            rated = {r[0] for r in db.execute("SELECT sample FROM analyst_scores WHERE reader=?",(user,))}
            pending = [o for o in assessment.observe(db,datetime.now(UTC))[0]+assessment.earlier(db) if o["id"] not in rated]
            return dict(readOnly=True, readerFeedback=True, halted=halted(db),
                        controls=dict(overlay=True), observations=pending)

    @contextmanager
    def append_only(table):
        # No schema bootstrap, no arbitrary target paths, no trading connection.
        def permit(action, name, column, schema, trigger):
            if action in (sqlite3.SQLITE_READ,sqlite3.SQLITE_SELECT,sqlite3.SQLITE_FUNCTION,
                          sqlite3.SQLITE_TRANSACTION):
                return sqlite3.SQLITE_OK
            if action==sqlite3.SQLITE_INSERT and schema=="main" and name==table and not trigger:
                return sqlite3.SQLITE_OK
            return sqlite3.SQLITE_DENY
        try:
            with closing(sqlite3.connect(path.as_uri()+"?mode=rw",uri=True,timeout=2)) as db, db:
                db.row_factory = sqlite3.Row
                db.execute("PRAGMA foreign_keys=ON")
                db.set_authorizer(permit)
                db.execute("BEGIN IMMEDIATE")
                yield db
        except (sqlite3.IntegrityError,ValueError) as exc:
            raise HTTPException(409,"Response unavailable or already submitted") from exc
        except sqlite3.Error as exc:
            raise HTTPException(503,"Analyst feedback unavailable") from exc

    def published(db,rid):
        return one(db,"""SELECT b.data FROM briefings b JOIN runs r USING(id)
            WHERE r.id=? AND r.status='published' AND r.mode='current'""",(rid,))

    @api.post("/reader/score",status_code=201)
    def score(body: Score,user: str=Depends(auth)):
        if body.position is not None or body.critical:
            raise HTTPException(422,"Study administration requires DEV")
        with append_only("analyst_scores") as db:
            published(db,body.sample)
            assessment.record(db,user,body,datetime.now(UTC))
        return {"saved":True}

    @api.post("/reader/feedback",status_code=201)
    def feedback(body: Feedback,user: str=Depends(auth)):
        with append_only("feedback") as db:
            published(db,body.briefing_id)
            db.execute("INSERT INTO feedback VALUES(?,?,?,?,?,?)",
                       (uuid4().hex,body.briefing_id,user,body.rating,body.note,journal.now()))
        return {"saved":True}

    @api.post("/reader/{rid}/views",status_code=201)
    def view(rid: str,body: View,user: str=Depends(auth)):
        with append_only("analyst_views") as db:
            zones = json.loads(published(db,rid)["data"])["zones"]
            if not any(z["id"]==body.zone_id for z in zones):
                raise HTTPException(404,"Unknown zone")
            db.execute("INSERT INTO analyst_views VALUES(?,?,?,?)",(rid,body.zone_id,user,journal.now()))
        return {"saved":True}

    @api.get("/health")
    def health(source: Source="mt5:XAUUSDm"):
        from .market_analyst import schedule
        with reader() as db:
            return schedule.health(db, source, datetime.now(UTC))

    @api.get("/latest")
    def latest(source: Source="mt5:XAUUSDm", mode: Mode="current"):
        with reader() as db:
            row = db.execute("""SELECT id FROM runs WHERE source=? AND mode=? AND status='published'
                                ORDER BY as_of DESC LIMIT 1""", (source, mode)).fetchone()
            return dict(report=detail(db,row[0]) if row else None,last_run=None,last_failure=None)

    @api.get("/briefings")
    def listing(source: Source="mt5:XAUUSDm", mode: Mode="current",
                limit: int=Query(20,ge=1,le=100), offset: int=Query(0,ge=0)):
        with reader() as db:
            return [dict(r) for r in db.execute("""SELECT id,source,as_of,mode,published,previous_id
                FROM runs JOIN briefings USING(id) WHERE source=? AND mode=? AND status='published'
                ORDER BY as_of DESC LIMIT ? OFFSET ?""",(source,mode,limit,offset))]

    @api.get("/briefings/{rid}")
    def report(rid: str):
        with reader() as db:
            one(db,"SELECT id FROM runs WHERE id=? AND status='published'",(rid,))
            return detail(db,rid)

    @api.get("/scenarios/{sid}/events")
    def events(sid: str):
        with reader() as db:
            row = one(db,"""SELECT s.* FROM scenarios s JOIN runs r ON r.id=s.briefing_id
                            WHERE s.id=? AND r.status='published'""",(sid,))
            row["events"] = [dict(at=r["at"],kind=r["kind"],details=json.loads(r["details"]))
                             for r in db.execute("""SELECT * FROM scenario_events WHERE scenario_id=?
                                                  ORDER BY at,rowid""",(sid,))]
            return row

    app.include_router(api)
