"""Only Python assigns price levels, direction, source references and timestamps."""
import re
import unicodedata

from pydantic import Field

from .schemas import Briefing, Contract, Text
from .evidence import stable_id
from .snapshot import parse, trading_expiry


class Selection(Contract):
    choice: Text
    support: Text
    counter: Text
    thesis: Text
    counterargument: Text


class Analysis(Contract):
    summary: Text
    change: Text
    bull: Text
    bear: Text
    wait_for: Text
    reconsider_if: Text
    scenarios: list[Selection] = Field(max_length=3)


def check_prose(text):
    text = "".join(c for c in unicodedata.normalize("NFKC", text)
                   if unicodedata.category(c) != "Cf")
    plain = re.sub(r"\b(?:M15|H1|H4|D1)\b", "", text)
    folded = "".join(c for c in unicodedata.normalize("NFD", plain.casefold())
                     if not unicodedata.combining(c)).replace("đ", "d")
    # Execution, macro news and formal invalidation are never authored by the model.
    # Descriptions of buying or selling pressure are allowed.
    scoped = re.sub(r"\b(?:lực|áp lực|sức|phe|bên|đà)\s+(?:mua|bán)\b", "", plain, flags=re.I)
    words = re.sub(r"[^a-z]+", " ", folded)
    if re.search(
        r"\b(?:non ?farm(?: payrolls?)?|payrolls?|bang luong|that nghiep|pmi|ppi|"
        r"tin (?:da |vua )?(?:cong bo|ra)|du lieu kinh te|bao cao viec lam|"
        r"tin (?:my|nong|nong nghiep)|cong bo|employment report|interest rates?|"
        r"(?:mo|dong|tang|giam|giu|dao|vao|thoat|tat|them|quan ly|cat|giam bot) "
        r"(?:[a-z]+ ){0,3}vi the|"
        r"chot (?:lai|lo)|cat lo|ty le thang|win ?rate|open (?:a )?position|"
        r"dat cuoc|giai ngan|vao tien|danh (?:len|xuong))\b", words,
    ):
        raise ValueError("unsupported market claim or execution instruction")
    if re.search(r"\b(?:mua|bán)\b", scoped, re.I) or re.search(
        r"\b(?:ban ngay|ban vang|vao lenh|lenh|tai khoan|khoi luong giao dich|"
        r"dat ban|nen ban|hay ban|short|long|entry|stoploss|takeprofit|"
        r"fed|fomc|ecb|cpi|nfp|pce|gdp|dxy|lai suat|lam phat|tin tuc|vi mo|"
        r"ngan hang trung uong|tin kinh te|chac chan|dam bao|xac suat|"
        r"vo hieu|huy kich ban|mat hieu luc|het han)\b",
        words,
    ):
        raise ValueError("out-of-scope execution, news or formal condition")
    if len(text) > 900 or re.search(
        r"[\d<>#`{}\[\]|\n\r]|\b(?:arm|buy|sell|lot|sl|tp|stop loss|take profit|"
        r"vào lệnh|đặt lệnh|mở lệnh|chốt lời|cắt lỗ|nghìn|trăm|ngàn|triệu|FOMC|NFP|CPI)\b",
        plain, re.I,
    ):
        raise ValueError("unsupported number, execution instruction or markup")


def packet(snapshot, zones, previous=None):
    if zones["data_status"] == "blocked" or not zones.get("price"):
        raise ValueError("blocked snapshot")
    evidence, areas, candles, profiles, pivots = {}, {}, {}, {}, {}
    for i, z in enumerate(zones["zones"], 1):
        area = {k: z[k] for k in ("role", "low", "high", "state", "conflicts")}
        # Rank, ATR width and touches change between runs. Keep identity tied to
        # the anchor candles, source, projection method and side instead.
        roots = [zones["evidence"][key] for key in z["seed_ids"]]
        lineage = sorted((e["group"], e["kind"], e["details"].get("ratio", 0)) for e in roots)
        area["zone_id"] = stable_id("zone-", [zones["symbol"], zones["source"], z["role"], lineage])
        area["tests"] = len(z["touches"])
        for field, key in (("support", "seed_ids"), ("context", "supporting_ids"), ("counter", "opposing_ids")):
            area[field] = []
            for eid in z[key]:
                e = zones["evidence"][eid]
                alias = "E" + str(len(evidence)+1)
                if e["kind"] == "swing":
                    tf = e["timeframe"]
                    side = "high" if e["role"] == "resistance" else "low"
                    stamp = e["details"]["pivot_time"]
                    pivot = next((bar for bar in snapshot["frames"][tf]["candles"]
                                  if bar["open_time"] == stamp), None)
                    if (not pivot or abs(pivot[side]-e["low"]) > snapshot["tick_size"]/2 + 1e-9
                            or e["confirmed_at"] > snapshot["as_of_utc"]):
                        raise ValueError("unverified swing candle")
                    pivots[alias] = dict(tf=tf, field=side, price=e["low"], pivot_time=stamp,
                                         confirmed_at=e["confirmed_at"], candle_times=e["candle_times"])
                evidence[alias] = e["reason"] + " · " + e["formed_at"]
                area[field].append(alias)
        areas[f"Z{i}"] = area
    directions = {"up": [], "down": []}
    for tf in ("H1", "M15"):
        rows = snapshot["frames"][tf]["candles"][-8:]
        candles[tf] = [{k: r[k] for k in ("close_time", "open", "high", "low", "close")} for r in rows]
        first, last = rows[0]["open"], rows[-1]["close"]
        if last != first:
            directions["up" if last > first else "down"].append(tf)
            evidence[tf] = f"{tf} · 8 nến từ {first} đến {last}"
    for tf, leg in zones["legs"].items():
        a, b = leg["anchors"]
        key = "leg_" + tf
        evidence[key] = f"Nhịp {tf} từ {a['price']} đến {b['price']}"
        directions["up" if a["price"] < b["price"] else "down"].append(key)
    for name, vp in snapshot["tick_volume_profiles"].items():
        if vp["status"] == "ready":
            profiles[name] = {k: vp[k] for k in ("poc", "vah", "val")}
    choices = {}
    for zid, z in areas.items():
        if z["state"] != "near":
            continue
        for up in (True, False):
            rejection = up == (z["role"] == "support")
            direction, opposite = ("up", "down") if up else ("down", "up")
            supporting = directions[direction] + (z["support"] if rejection else z["counter"])
            opposing = directions[opposite] + (z["counter"] if rejection else z["support"])
            # A reference must still be ahead of both the trigger and the last close.
            options = [(a["low"] if up else a["high"], key) for key, a in areas.items()
                       if (a["low"] > max(z["high"], zones["price"]) if up else
                           a["high"] < min(z["low"], zones["price"]))]
            if not options or not supporting or not opposing:
                continue
            target, ref = (min if up else max)(options)
            choices[f"{zid}_{direction}"] = dict(
                zone=zid, direction=direction, kind="rejection" if rejection else "breakout",
                support=supporting, counter=opposing, target=target, target_zone=ref,
                confirm=z["high" if up else "low"], invalidate=z["low" if up else "high"])
    return dict(symbol=zones["symbol"], source=zones["source"], as_of=zones["as_of_utc"],
                missing=zones["missing"], price=zones["price"], bias=zones["bias"]["value"],
                candles=candles, legs=zones["legs"], tick_volume=profiles, zones=areas,
                evidence=evidence, pivots=pivots, choices=choices, previous=previous)


def validate(raw, data, generated, hours=4):
    answer = Analysis.model_validate_json(raw, strict=True)
    def check_context(text):
        check_prose(text)
        if not data["tick_volume"] and re.search(r"\b(?:POC|VAH|VAL|volume profile)\b", text, re.I):
            raise ValueError("volume profile unavailable")
        for tf in ("D1", "H4"):
            if tf not in data["legs"]:
                claims = re.sub(rf"\b(?:chưa có|thiếu|không có) (?:dữ liệu )?{tf}\b(?=[.,;]|$)", "", text, flags=re.I)
                if re.search(rf"\b{tf}\b", claims, re.I):
                    raise ValueError(f"unsupported timeframe {tf}")

    for key, value in answer.model_dump().items():
        if key != "scenarios":
            check_context(value)
    cutoff = parse(data["as_of"])
    if not 0 < hours <= 24 or int(hours * 4) != hours * 4:
        raise ValueError("invalid horizon")
    horizon = int(hours * 4)
    expiry = trading_expiry(cutoff, horizon)
    zone_ids = {k: z.get("zone_id") or stable_id("zone-", [
        data["symbol"], data["source"], z["role"], z["low"], z["high"]
    ]) for k, z in data["zones"].items()}
    levels, scenarios, priority, seen = {}, [], [], set()
    for pick in answer.scenarios:
        check_context(pick.thesis)
        check_context(pick.counterargument)
        opt = data["choices"].get(pick.choice)
        if not opt or pick.choice in seen or pick.thesis.casefold() == pick.counterargument.casefold():
            raise ValueError("unknown, repeated or contradictory scenario")
        seen.add(pick.choice)
        if (pick.support not in opt["support"] or pick.counter not in opt["counter"]
                or pick.support == pick.counter):
            raise ValueError("evidence not applicable to scenario")
        zid = opt["zone"]
        zone = data["zones"][zid]
        up = opt["direction"] == "up"
        lo, hi = zone["low"], zone["high"]
        target_zone = data["zones"][opt["target_zone"]]
        expected = "rejection" if up == (zone["role"] == "support") else "breakout"
        if (zone["state"] != "near" or lo >= hi or opt["kind"] != expected
                or opt["direction"] not in ("up", "down") or pick.choice != zid + "_" + opt["direction"]
                or opt["confirm"] != (hi if up else lo) or opt["invalidate"] != (lo if up else hi)
                or opt["target"] != target_zone["low" if up else "high"]
                or (opt["target"] <= max(hi, data["price"]) if up else
                    opt["target"] >= min(lo, data["price"]))):
            raise ValueError("invalid price geometry")
        identity = zone_ids[zid]
        if identity not in priority:
            priority.append(identity)
        op = "close_above" if up else "close_below"
        previous = (data.get("previous") or {}).get("scenarios", [])
        parent = next((s for s in previous if s["zone"] == identity and s["op"] == op
                       and parse(s["expires"]) > cutoff), None)
        sid = stable_id("scenario-", [data["symbol"], data["source"], cutoff.isoformat(),
                                      identity, op, opt["kind"], lo, hi, opt["target"], horizon])
        for k in ("confirm", "invalidate", "target"):
            levels[f"{sid}_{k}"] = opt[k]
        scenarios.append(dict(
            id=sid, display_id=pick.choice, zone_id=identity, horizon_m15=horizon,
            scenario_version=parent["version"] + 1 if parent else 1,
            parent_scenario_id=parent["id"] if parent else None,
            thesis=pick.thesis, counterargument=pick.counterargument,
            supporting_evidence=[pick.support], counter_evidence=[pick.counter],
            activate=dict(op="touch_zone", tf="M15", ref=identity),
            confirm=dict(op=op,
                         tf="M15" if opt["kind"] == "rejection" else "H1", ref=sid+"_confirm"),
            invalidate=dict(op="close_below" if up else "close_above", tf="H1", ref=sid+"_invalidate"),
            objective_ids=[sid+"_target"], expires_at_utc=expiry))
    areas = [dict(id=zone_ids[k], display_id=k, low=v["low"], high=v["high"], reason=data["evidence"][v["support"][0]],
                  evidence_ids=v["support"] + v["context"]) for k, v in data["zones"].items()]
    return Briefing(schema_version=2, replay=True, symbol=data["symbol"], as_of_utc=cutoff,
                    generated_at_utc=generated, data_status="degraded" if data["missing"] else "ready",
                    missing=data["missing"], summary=answer.summary, change=answer.change if data["previous"]
                    else "Chưa có báo cáo trước cùng nguồn để đối chiếu.",
                    wait_for=answer.wait_for, reconsider_if=answer.reconsider_if,
                    evidence=data["evidence"], levels=levels, priority_zone_ids=priority,
                    zones=areas, scenarios=scenarios), answer
