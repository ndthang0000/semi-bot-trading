"""Authenticated LIVE reader for published reports in the sibling DEV checkout."""
import sqlite3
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
    def status():
        with reader() as db:
            return dict(readOnly=True, halted=halted(db), controls=dict(overlay=True), observations=[])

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
            import json
            row["events"] = [dict(at=r["at"],kind=r["kind"],details=json.loads(r["details"]))
                             for r in db.execute("""SELECT * FROM scenario_events WHERE scenario_id=?
                                                  ORDER BY at,rowid""",(sid,))]
            return row

    app.include_router(api)
