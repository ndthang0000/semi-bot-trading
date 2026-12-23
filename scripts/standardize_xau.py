"""Phase 8.1. Stage genuine Exness bars and migrate only backed-up XAUUSD histories."""
import argparse
import hashlib
import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from semi_bot_trading.candle_sync import BROKER, SOURCE, SYMBOL, LIMITS, closed_rates


def connect(path, mode="ro"):
    return sqlite3.connect(path.resolve().as_uri()+"?mode="+mode, uri=True, timeout=10)


def checksum(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def verify(folder, label):
    path = folder/(label+".sqlite3")
    if checksum(path) != json.loads((folder/"sha256.json").read_text())[label]:
        raise ValueError("Backup checksum mismatch")
    return path


def stage(folder, terminal):
    import MetaTrader5 as mt
    starts = {}
    for label in ("dev","live"):
        with closing(connect(verify(folder,label))) as db:
            for tf,start in db.execute("SELECT timeframe,min(open_time) FROM candles WHERE symbol=? GROUP BY timeframe",(SYMBOL,)):
                starts[tf] = min(start,starts.get(tf,start))
    target = folder/"standard.sqlite3"
    target.touch(exist_ok=False)
    if not mt.initialize(str(terminal), timeout=15000):
        raise RuntimeError(mt.last_error())
    try:
        now = datetime.now(UTC)
        info = mt.terminal_info()
        if not info.connected or not mt.symbol_info(BROKER):
            raise ValueError("No Standard feed")
        with closing(connect(target,"rw")) as db, db:
            db.execute("""CREATE TABLE bars(id PRIMARY KEY,symbol,timeframe,open_time,close_time,
                       open,high,low,close,volume,source,UNIQUE(timeframe,open_time))""")
            for tf,start in starts.items():
                if tf not in LIMITS:
                    raise ValueError(tf)
                rates = mt.copy_rates_from_pos(BROKER,getattr(mt,"TIMEFRAME_"+tf),0,min(99999,info.maxbars-1))
                if rates is None:
                    raise RuntimeError(mt.last_error())
                bars = closed_rates(rates,tf,now)
                if bars[0].open_time > datetime.fromisoformat(start):
                    raise ValueError("Insufficient coverage "+tf)
                rows = [(b.id,SYMBOL,tf,b.open_time.isoformat(),b.close_time.isoformat(),
                         b.open,b.high,b.low,b.close,b.volume,SOURCE) for b in bars if b.open_time.isoformat()>=start]
                db.executemany("INSERT INTO bars VALUES(?,?,?,?,?,?,?,?,?,?,?)",rows)
                print(tf,len(rows),rows[0][3],rows[-1][4],flush=True)
    finally:
        mt.shutdown()
    (folder/"standard.sha256").write_text(checksum(target))



def check(db, sql, message):
    if db.execute(sql).fetchone():
        raise ValueError(message)


def migrate(db):
    # The archive is immutable. Match keys AND prices, including nullable volume.
    check(db, """SELECT 1 FROM candles c LEFT JOIN st.bars b ON b.id=c.id
        WHERE c.symbol='XAUUSD' AND (b.id IS NULL OR c.timeframe!=b.timeframe OR
        c.open_time!=b.open_time OR c.close_time!=b.close_time OR b.source!='mt5:XAUUSDm'
        OR (c.source=b.source AND (c.open,c.high,c.low,c.close,c.volume)
            IS NOT (b.open,b.high,b.low,b.close,b.volume))) LIMIT 1""","Missing coverage or changed Standard bar")
    check(db, """SELECT 1 FROM st.bars WHERE symbol!='XAUUSD' OR source!='mt5:XAUUSDm' LIMIT 1""","Unexpected staging source")
    check(db, """SELECT 1 FROM live_candles WHERE symbol='XAUUSD' AND source IS NOT 'mt5:XAUUSDm'""","Unexpected forming feed")
    fields = "id,symbol,timeframe,open_time,close_time,open,high,low,close,volume,source"
    def columns(alias):
        return ",".join(alias+"."+field for field in fields.split(","))
    check(db, f"""SELECT 1 FROM candles c LEFT JOIN backup.candles b ON c.id=b.id
        WHERE c.symbol='XAUUSD' AND c.source!='mt5:XAUUSDm' AND
        ({columns("c")}) IS NOT ({columns("b")}) LIMIT 1""","Unbacked legacy data")
    check(db, """SELECT 1 FROM analyst_candle_overlaps a LEFT JOIN st.bars b
        ON a.timeframe=b.timeframe AND a.open_time=b.open_time WHERE a.symbol='XAUUSD' AND
        (a.source,a.close_time,a.open,a.high,a.low,a.close,a.volume) IS NOT
        (b.source,b.close_time,b.open,b.high,b.low,b.close,b.volume) LIMIT 1""","Overlap mismatch")
    db.execute("""CREATE TABLE IF NOT EXISTS xau_legacy_archive AS
                  SELECT * FROM candles WHERE 0""")
    moved = db.execute("""INSERT INTO xau_legacy_archive SELECT * FROM candles
                          WHERE symbol='XAUUSD' AND source!='mt5:XAUUSDm'""").rowcount
    changed = db.execute(f"""INSERT INTO candles({fields}) SELECT {fields} FROM st.bars WHERE 1
        ON CONFLICT(symbol,timeframe,open_time) DO UPDATE SET
        open=excluded.open,high=excluded.high,low=excluded.low,close=excluded.close,
        volume=excluded.volume,source=excluded.source,created_at=CURRENT_TIMESTAMP
        WHERE candles.source!=excluded.source""").rowcount
    db.execute("DELETE FROM analyst_candle_overlaps WHERE symbol='XAUUSD' AND source='mt5:XAUUSDm'")
    for table in ("candles","live_candles","analyst_candle_overlaps"):
        for op in ("INSERT","UPDATE"):
            db.execute(f"""CREATE TRIGGER IF NOT EXISTS xau_standard_{table}_{op}
            BEFORE {op} ON {table} WHEN NEW.symbol='XAUUSD' AND NEW.source IS NOT 'mt5:XAUUSDm'
            BEGIN SELECT RAISE(ABORT,'XAUUSD requires mt5:XAUUSDm'); END""")
    check(db, f"""SELECT 1 FROM st.bars b LEFT JOIN candles c ON c.id=b.id
        WHERE ({columns("c")}) IS NOT ({columns("b")}) LIMIT 1""","Migration mismatch")
    check(db,"SELECT 1 FROM candles WHERE symbol='XAUUSD' AND source IS NOT 'mt5:XAUUSDm' LIMIT 1","Mixed history")
    return dict(archived=moved,added=changed-moved,total=db.execute(
        "SELECT count(*) FROM candles WHERE symbol='XAUUSD'").fetchone()[0])


def apply(folder, label, path):
    backup = verify(folder,label)
    stage_path = folder/"standard.sqlite3"
    if checksum(stage_path)!=(folder/"standard.sha256").read_text():
        raise ValueError("Staging checksum mismatch")
    if path.resolve() in (backup.resolve(),stage_path.resolve()):
        raise ValueError("Reserved path")
    with closing(connect(path,"rw")) as db:
        db.execute("PRAGMA foreign_keys=ON")
        for alias,name in (("st",stage_path),("backup",backup)):
            db.execute(f"ATTACH ? AS {alias}",(name.resolve().as_uri()+"?mode=ro",))
        db.execute("PRAGMA cache_size=-256000")
        db.execute("PRAGMA st.cache_size=-128000")
        db.execute("PRAGMA backup.cache_size=-128000")
        with db:
            db.execute("BEGIN IMMEDIATE")
            result = migrate(db)
        return result


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder",type=Path)
    parser.add_argument("label",choices=["dev","live"])
    parser.add_argument("database",type=Path)
    args = parser.parse_args()
    print(apply(args.folder,args.label,args.database))
