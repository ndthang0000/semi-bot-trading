"""Manual DEV evaluation using frozen, offline cases. No scheduled jobs or journal writes."""

import argparse
import hashlib
import json
import secrets
import sqlite3
import time
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from semi_bot_trading.market_analyst import journal as j
from semi_bot_trading.market_analyst import runner as r
from semi_bot_trading.market_analyst import skill_v2 as v
from semi_bot_trading.market_analyst.render import markdown
from semi_bot_trading.market_analyst.schedule import VN

OUT = j.ROOT / "var/phase95"


def freeze(path):
    OUT.mkdir(exist_ok=True)
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        rows = db.execute("""select s.data,e.payload from snapshots s join analyst_exports e using(run_id)
        join runs r on r.id=s.run_id where mode='current' and status='published' and source='mt5:XAUUSDm'
        order by as_of desc limit 8""").fetchall()
        if len(rows) != 8:
            raise ValueError("Need eight reports")
        cases = []
        for raw, item in rows:
            snap = json.loads(raw)
            old = json.loads(item)
            data = old["packet"]
            prev = data["previous"]
            if (
                prev
                and not db.execute(
                    "SELECT 1 FROM runs JOIN briefings USING(id) WHERE artifact=? AND source=? AND mode='current' AND published<=? AND as_of=?",
                    (prev["run"], data["source"], data["as_of"], prev["as_of"]),
                ).fetchone()
            ):
                raise ValueError("prior unavailable at cutoff")
            zones = r.build_map(snap, intraday=True)
            packet = r.packet(snap, zones, prev)
            if packet != data:
                raise ValueError("Baseline packet mismatch")
            enriched = v.enrich(packet, snap, zones)
            _, payload, _ = v.compile_prompt(enriched, r.SKILL, r.MAX_BYTES)
            cases.append(
                dict(
                    input=enriched,
                    baseline=markdown(old),
                    hash=snap["data_hash"],
                    v1_model=old.get("model"),
                    bytes=len(payload),
                    flip=secrets.randbelow(2),
                )
            )
        with (OUT / "cases.json").open("x", encoding="utf8") as f:
            json.dump(cases, f, ensure_ascii=False)
        print([x["bytes"] for x in cases])


def blind(body):
    import re

    return "\n".join(
        re.sub(r"^\*\*(LIVE|DEV|Replay) · ", "**", line)
        for line in body.splitlines()
        if not line.startswith("Lập lúc ")
    )


def run(index):
    case = json.loads((OUT / "cases.json").read_text("utf8"))[index - 1]
    data, payload, skill_hash = v.compile_prompt(case["input"], r.SKILL, r.MAX_BYTES)
    now = datetime.now(UTC)
    day = str(now.astimezone(VN).date())
    if len(list(OUT.glob(day + "-*.attempt"))) >= 2:
        raise ValueError("Two manual comparisons per day")
    exe, env = r.login()
    target = OUT / f"case-{index}"
    target.mkdir()
    (OUT / f"{day}-{index}.attempt").touch(exist_ok=False)
    slot = r.reserve(r.OUT, now)
    r.write(slot/"comparison.json",dict(case=index,started=now.isoformat()))
    start = time.monotonic()
    (target / "prompt.txt").write_bytes(payload)
    try:
        raw, usage, *model = r.invoke(exe, env, payload, v.AnalysisV2)
        (target / "raw.json").write_bytes(raw)
        b, a = v.verify(raw, data, now)
        item = dict(
            briefing=b.model_dump(mode="json"),
            source=data["source"],
            analysis=a.model_dump(),
            packet=data,
            environment="DEV",
        )
        r.write(target / "validated.json", item)
        (target / "report.md").write_text(markdown(item), "utf8")
        cards = [case["baseline"], markdown(item)]
        if case["flip"]:
            cards.reverse()
        for label, body in zip("AB", cards):
            (target / (label + ".md")).write_text(blind(body), "utf8")
        r.write(
            target / "metrics.json",
            dict(
                seconds=time.monotonic() - start,
                bytes=len(payload),
                model=model,
                usage=usage,
                skill_hash=skill_hash,
                input_hash=hashlib.sha256(payload).hexdigest(),
            ),
        )
        print("validated", index, len(a.zone_notes), len(a.scenarios))
    except Exception as exc:
        r.write(target / "failure.json", dict(error=str(exc)[:300]))
        raise


if __name__ == "__main__":
    if j.ENV != "DEV":
        raise SystemExit("DEV only")
    parser = argparse.ArgumentParser()
    g = parser.add_mutually_exclusive_group(required=True)
    g.add_argument("--freeze", type=Path)
    g.add_argument("--case", type=int, choices=range(1, 9))
    args = parser.parse_args()
    if args.freeze:
        freeze(args.freeze)
    else:
        run(args.case)
