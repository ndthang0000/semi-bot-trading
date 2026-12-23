"""Offline reconciliation of five original Codex artifacts against candles and the API projection."""
import argparse
from pathlib import Path
import hashlib
import json
import sqlite3
from contextlib import closing

from semi_bot_trading.market_analyst import journal as j, routes, runner, worker
from semi_bot_trading.market_analyst.render import markdown
from semi_bot_trading.market_analyst.schemas import Briefing
from semi_bot_trading.market_analyst.snapshot import build_snapshot, parse
from semi_bot_trading.market_analyst.validation import validate
from scripts.replay_market_analyst_dev import require


def compare(db, feed, name, target):
    path = runner.OUT/name/"approved.json"
    raw = path.read_bytes()
    old = json.loads(raw)
    original = Briefing.model_validate(old["briefing"])
    answer = j.encode(old["analysis"])
    validate(answer,old["packet"],original.generated_at_utc)
    snap = build_snapshot(feed,original.as_of_utc,source=old["source"])
    data,_,_ = runner.prepare(snap,runner.OUT)
    new,_ = validate(answer,data,original.generated_at_utc)
    rid = db.execute("SELECT id FROM runs WHERE artifact=? AND status='published'",(name,)).fetchone()[0]
    api = routes.detail(db,rid)
    require([(z.low,z.high) for z in original.zones]==[(z.low,z.high) for z in new.zones],name+" zone drift")
    require([j.geometry(original,s)[:-1] for s in original.scenarios]==
            [j.geometry(new,s)[:-1] for s in new.scenarios],name+" scenario drift")
    pivots = []
    for alias,text in original.evidence.items():
        if " Swing " not in text:
            continue
        label, stamp = text.rsplit(" · ",1)
        tf,_,side,_,value = label.split()
        field = {"B":"high","E":"low"}[side]
        bar = api["source_bars"][alias]
        require(bar["tf"]==tf and abs(bar[field]-float(value))<0.00051,name+" pivot OHLC mismatch")
        require(api["briefing"]["evidence"][alias]==label+" · "+bar["open_time"],name+" API stamp")
        require(any(p["tf"]==tf and p["field"]==field and p["pivot_time"]==bar["open_time"]
                    and abs(p["price"]-float(value))<0.00051 for p in data["pivots"].values()),name+" anchor drift")
        pivots.append(dict(ref=alias,label=label,original=stamp,verified=bar["open_time"],
                           corrected=bar["open_time"]!=stamp,ohlc=bar))
    rendered = markdown(dict(source=old["source"],briefing=new.model_dump(mode="json"),
                             packet=data,analysis=old["analysis"]))
    audit = ["", "## Đối chiếu Swing · UTC", ""]
    for p in pivots:
        audit.append(f"- {p['label']} · {p['verified']}" +
                     (f" (sửa mốc cũ {p['original']})" if p["corrected"] else ""))
    (target/(name+".md")).write_text("Bản dựng lại Phase 7.1 từ phản hồi đã lưu.\n\n"+rendered+
                                     "\n".join(audit)+"\n",encoding="utf8")
    require(path.read_bytes()==raw,"original modified")
    return dict(run=name,sha256=hashlib.sha256(raw).hexdigest(),as_of=old["as_of"],source=old["source"],
                zones=len(new.zones),scenarios=len(new.scenarios),pivots=pivots,
                missing=new.missing,zone_match=True,condition_prices_match=True,
                original_expiries=[s.expires_at_utc.isoformat() for s in original.scenarios],
                revised_expiries=[s.expires_at_utc.isoformat() for s in new.scenarios])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--legacy-archive", type=Path, help="Pre-migration DEV database")
    archive = parser.parse_args().legacy_archive
    if archive:
        j.FEED = archive.resolve()
    target = j.ROOT/"var/market-analyst-phase71"
    target.mkdir(exist_ok=True)
    with closing(sqlite3.connect(j.DB.as_uri()+"?mode=ro",uri=True)) as db, closing(worker.feed()) as feed:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        results = [compare(db,feed,f"2026-12-13-{i:02}",target) for i in range(1,6)]
    pivots = [p for result in results for p in result["pivots"]]
    summary = dict(reports=len(results),zones=sum(r["zones"] for r in results),
                   scenarios=sum(r["scenarios"] for r in results),pivots=len(pivots),
                   corrected=sum(p["corrected"] for p in pivots),
                   expiry_changes=sum(r["original_expiries"]!=r["revised_expiries"] for r in results))
    (target/"audit.json").write_text(json.dumps(dict(summary=summary,reports=results),
                                               ensure_ascii=False,indent=2),encoding="utf8")
    print(summary)


if __name__=="__main__":
    main()
