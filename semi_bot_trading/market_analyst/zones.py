"""Build the deterministic zone baseline from a closed-candle snapshot."""
import argparse
import json
import tomllib
from pathlib import Path

from ..config import load_config
from .evidence import evidence, fmt, h1_context, quantize, reference_evidence, stable_id
from .snapshot import ROOT

CONFIG = ROOT / "config/trading.toml"


def settings():
    with CONFIG.open("rb") as f:
        return tomllib.load(f)["market_analyst"]["zones"]


def seeds(frame, tf, cfg, tick):
    pivots, atr = frame["zigzag"], frame["atr14"]
    if len(pivots) < 2 or not atr or atr <= 0:
        return []
    a, b = pivots[-2:]
    if a["time"] >= b["time"] or a["side"] == b["side"]:
        return []
    up = b["side"] == "high"
    start, end = a["price"], b["price"]
    span = (end-start) if up else (start-end)
    if span < atr * cfg["min_leg_atr"]:
        return []
    times = [a["time"], b["time"]]
    confirmed = max(a["confirmed_at"], b["confirmed_at"])
    group = stable_id("L", [tf, times])
    result = []

    def add(kind, price, role, label, **details):
        price = quantize(price, tick)
        if price <= 0:
            return
        result.append(evidence(kind, tf, price, price, times, confirmed, group,
                               f"{tf} {label} = {fmt(price)}", role,
                               anchors=[a, b], direction="up" if up else "down", **details))

    for direction, pivot, role, name in ((1, max(start, end), "resistance", "B"),
                                          (-1, min(start, end), "support", "E")):
        sign = "+" if direction > 0 else "−"
        add("swing", pivot, role, f"Swing {name}", pivot_time=a["time"] if pivot == start else b["time"])
        for ratio in cfg["atr_offsets"]:
            add("offset", pivot + direction * ratio * atr, role, f"{name} {sign} {ratio} ATR",
                ratio=ratio, atr=atr, atr_as_of=frame["last_close"])
        for ratio in cfg["extensions"]:
            add("extension", pivot + direction * (ratio - 1) * span, role,
                f"Extension {ratio} {'trên B' if direction > 0 else 'dưới E'}", ratio=ratio)
    for ratio in cfg["retracements"]:
        add("retracement", end + ratio * (start - end), "support" if up else "resistance",
            f"Fibo hồi {ratio}", ratio=ratio)
    return result


def clusters(items, width, cap, tick):
    groups = []
    for e in sorted(items, key=lambda x: (x["role"], x["low"], x["id"])):
        lo, hi = (quantize(e["low"] + sign * width, tick) for sign in (-1, 1))
        if (groups and groups[-1]["role"] == e["role"] and lo <= groups[-1]["high"]
                and hi - groups[-1]["low"] <= cap):
            groups[-1]["high"] = hi
            groups[-1]["seeds"].append(e)
        else:
            groups.append(dict(role=e["role"], low=lo, high=hi, seeds=[e]))
    return groups


def lifecycle(bars, since, role, lo, hi):
    touches, inside = [], False
    for b in bars:
        if b["open_time"] < since:
            continue
        contact = b["low"] <= hi and b["high"] >= lo
        if contact and not inside:
            touches.append(b["open_time"])
        inside = contact
        if (b["close"] < lo if role == "support" else b["close"] > hi):
            return touches, b["close_time"]
    return touches, None


def rank(group, observations, bars, atr, price, bias, cfg):
    lo, hi, role = group["low"], group["high"], group["role"]
    seeds_ = group["seeds"]
    since = max(e["confirmed_at"] for e in seeds_)
    touches, broken = lifecycle(bars, since, role, lo, hi)
    distance = max(0, lo-price, price-hi) / atr
    related = [e for e in observations if e["low"] <= hi and e["high"] >= lo]
    support = [e for e in related if e["role"] in (None, role)]
    against = [e for e in related if e["role"] not in (None, role)]
    conflicts = [e["reason"] for e in against]
    if bias == ("bearish" if role == "support" else "bullish"):
        conflicts.append("Cấu trúc H1 ngược hướng phản ứng kỳ vọng")
    # Count the same leg once. An extra observation sharing a source bar
    # with a seed or a previously counted observation adds no confirmation.
    groups = set()
    used = set()
    for e in seeds_ + support:
        times = set(e["candle_times"])
        if not times.intersection(used) and not e["group"].startswith("reference:"):
            groups.add(e["group"])
        used.update(times)
    parts = dict(structure=max(cfg["structure_points"][e["kind"]] for e in seeds_),
                 freshness=max(0, cfg["fresh_points"] - len(touches)*cfg["touch_penalty"]),
                 confluence=min(cfg["max_confluence"], max(0, len(groups)-1))*cfg["confluence_points"],
                 proximity=round(cfg["distance_points"] * max(0, 1-distance/cfg["near_h1_atr"]), 2),
                 conflict=-len(conflicts)*cfg["conflict_penalty"])
    state = "broken" if broken else "near" if distance <= cfg["near_h1_atr"] else "far"
    if not broken and (price < lo if role == "support" else price > hi):
        state = "wrong_side"
    ids = [e["id"] for e in seeds_]
    return dict(id=stable_id("Z", [lo, hi, role, ids]), role=role, low=lo, high=hi,
                state=state, score=round(sum(parts.values()), 2), components=parts,
                distance_atr=round(distance, 4), confirmed_at=since, touches=touches, broken_at=broken,
                seed_ids=ids, supporting_ids=[e["id"] for e in support],
                opposing_ids=[e["id"] for e in against], conflicts=conflicts)


def intraday_points(snapshot, price, width):
    """Candidate levels for a current briefing, independent of structural legs."""
    tf = snapshot["frames"]["M15"]
    for pivot in tf["zigzag"][-4:]:
        value = pivot["price"]
        side = "support" if pivot["side"]=="low" else "resistance"
        yield evidence("intraday","M15",value,value,[pivot["time"]],pivot["confirmed_at"],
                       "M15:"+pivot["time"],f"M15 Swing {pivot['side']} = {fmt(value)}",side)
    for ref in reference_evidence(snapshot):
        if ref["kind"] not in ("asia","london","new_york","sunday","previous_day"):
            continue
        yield dict(ref,kind="intraday",group=ref["group"]+":"+ref["details"]["field"],
                   role="support" if ref["details"]["field"]=="low" else "resistance")
    vp = snapshot["tick_volume_profiles"].get("current_broker_day",{})
    if vp.get("status")=="ready":
        stamp = vp["last_bar_close"]
        for name in ("poc","vah","val"):
            value = quantize(vp[name],snapshot["tick_size"])
            if abs(price-value) <= width:
                continue
            yield evidence("intraday","M1",value,value,[stamp],stamp,"profile:"+name+":"+str(value),
                           f"{name.upper()} phiên hiện tại = {fmt(value)}",
                           "support" if value<price else "resistance")


def build_map(snapshot, cfg=None, *, intraday=False):
    cfg = cfg or settings()
    report = {k: snapshot[k] for k in ("symbol", "source", "as_of_utc", "data_status",
                                      "missing", "blockers", "data_hash")}
    report.update(formula_version=1, config=cfg, config_hash=stable_id("C", [cfg, CONFIG.read_text(encoding="utf8")]),
                  zones=[], priority_ids=[], evidence={}, legs={}, audit=[])
    h1 = snapshot["frames"]["H1"]
    if snapshot["data_status"] == "blocked" or not h1["atr14"]:
        return report
    atr, tick = h1["atr14"], snapshot["tick_size"]
    price = snapshot["frames"]["M15"]["candles"][-1]["close"]
    for f in snapshot["frames"].values():
        if any(b["close_time"] > snapshot["as_of_utc"] for b in f["candles"]) or any(
            p["confirmed_at"] > snapshot["as_of_utc"] for p in f["swings"] + f["zigzag"]):
            raise ValueError("future data in snapshot")
    if any(level and level["end"] > snapshot["as_of_utc"] for level in snapshot["levels"].values()):
        raise ValueError("future reference level")
    bias, observations = h1_context(snapshot, cfg, load_config(CONFIG))
    observations.extend(reference_evidence(snapshot))
    width = max(tick, atr * cfg["half_width_h1_atr"])
    report.update(price=price, atr_h1=atr, tick=tick, half_width=width, bias=bias)
    points = []
    for tf in cfg["frames"]:
        if tf in snapshot["missing"]:
            continue
        frame = snapshot["frames"][tf]
        levels = seeds(frame, tf, cfg, tick)
        if levels:
            report["legs"][tf] = dict(anchors=frame["zigzag"][-2:], atr=frame["atr14"])
            points.extend(levels)
    report["evidence"] = {e["id"]: e for e in points + observations}
    bars = h1["candles"]
    active = []
    cap = atr * cfg["max_width_h1_atr"]
    # A recently confirmed leg must not revive an older, already broken level.
    for point in points:
        group = clusters([point], width, cap, tick)[0]
        z = rank(group, [], bars, atr, price, bias["value"], cfg)
        if z["state"] in ("broken", "wrong_side"):
            report["audit"].append(z)
        elif z["confirmed_at"] < bars[0]["open_time"]:
            report["audit"].append(dict(z, state="partial"))
        else:
            active.append(point)
    for group in clusters(active, width, cap, tick):
        z = rank(group, observations, bars, atr, price, bias["value"], cfg)
        report["audit"].append(z)
    report["audit"].sort(key=lambda z: (z["state"] != "near", -z["score"], z["distance_atr"], z["id"]))
    report["zones"] = [z for z in report["audit"] if z["state"] in ("near", "far")][:cfg["max_zones"]]
    report["priority_ids"] = [z["id"] for z in report["zones"] if z["state"] == "near"][:cfg["max_priority"]]
    if intraday:
        # Reserve at most two positions, leaving the structural map intact
        # whenever a near intraday level overlaps an existing area.
        report["formula_version"] = 2
        local = []
        local_cfg = {**cfg,"structure_points":{**cfg["structure_points"],"intraday":20}}
        for point in intraday_points(snapshot,price,width):
            group = clusters([point],width,cap,tick)[0]
            z = rank(group,[],snapshot["frames"]["M15"]["candles"],atr,price,bias["value"],local_cfg)
            if z["state"]=="near":
                local.append((z,point))
        chosen = []
        ordered = sorted(local,key=lambda pair:pair[0]["distance_atr"])
        if ordered:
            ordered[1:] = sorted(ordered[1:],key=lambda pair:pair[0]["role"]==ordered[0][0]["role"])
        for z,point in ordered:
            if any(q["low"]<=z["high"] and q["high"]>=z["low"] for q in report["zones"]+chosen):
                continue
            if len(chosen)>=min(2,cfg["max_zones"]):
                break
            report["evidence"][point["id"]] = point
            report["audit"].append(z)
            chosen.append(z)
        if chosen:
            keep = sorted(report["zones"], key=lambda z:z["distance_atr"])[:cfg["max_zones"]-len(chosen)]
            report["zones"] = keep + chosen
            report["zones"].sort(key=lambda z:(z["state"]!="near",-z["score"]))
            report["priority_ids"] = [z["id"] for z in report["zones"] if z["state"]=="near"][:cfg["max_priority"]]
    return report


def markdown(report):
    labels = {"macro": "chưa có dữ liệu vĩ mô", "H1.gaps": "có khoảng trống H1",
              "current_broker_day": "profile phiên hiện tại chưa đủ M1",
              "previous_broker_day": "profile phiên trước chưa đủ M1"}
    warnings = [labels.get(k, k) for k in report["blockers"] + report["missing"]]
    lines = ["# XAUUSD · Bản đồ vùng giá", "",
             f"{report['source']} · {report['as_of_utc']} · {report['data_status']}",
             "", "Giới hạn dữ liệu — " + ", ".join(warnings or ["Không có"])]
    if "price" not in report:
        return "\n".join(lines + ["", "Dừng phân tích do thiếu dữ liệu hoặc thị trường đóng cửa."])
    lines += ["", f"Đóng M15 **{fmt(report['price'])}** · ATR(14) H1 **{report['atr_h1']:.3f}** · "
              f"Bias H1 **{report['bias']['value']}**", "", "## Nhịp đo đã xác nhận", ""]
    for tf, leg in report["legs"].items():
        a, b = leg["anchors"]
        lines.append(f"- {tf} · {fmt(a['price'])} ({a['time'][:16]}) → {fmt(b['price'])} ({b['time'][:16]}) "
                     f"· ATR {leg['atr']:.3f} · xác nhận {b['confirmed_at'][:16]} UTC")
    lines += ["", "## Vùng quan sát", "", "| Ưu tiên | Vùng | Vai trò | Cách giá (ATR H1) | Số lần test | Điểm |",
              "|---|---|---|---:|---:|---:|"]
    for z in report["zones"]:
        label = "★" if z["id"] in report["priority_ids"] else "Xa" if z["state"] == "far" else "Gần"
        role = "Hỗ trợ" if z["role"] == "support" else "Kháng cự"
        lines.append(f"| {label} | {fmt(z['low'])}–{fmt(z['high'])} | {role} | {z['distance_atr']} | "
                     f"{len(z['touches'])} | {z['score']} |")
    if not report["priority_ids"]:
        lines += ["", "Chưa có vùng đủ điều kiện ưu tiên."]
    lines += ["", f"Mỗi mốc mở rộng ±{report['half_width']:.3f} rồi làm tròn theo tick {report['tick']}. "
              "Gộp các khoảng cùng vai trò khi giao nhau và không vượt giới hạn độ rộng. "
              "Số lần test đo trên nến H1 sau xác nhận, dùng biên tại mốc báo cáo. Điểm dùng để xếp hạng."]
    for z in report["zones"]:
        lines += ["", f"### {fmt(z['low'])}–{fmt(z['high'])}", ""]
        for key in ("seed_ids", "supporting_ids"):
            for eid in z[key]:
                e = report["evidence"][eid]
                at = e["details"].get("pivot_time", e["formed_at"])
                lines.append(f"- {e['reason']} · {at[:16]} UTC")
        for reason in z["conflicts"]:
            lines.append(f"- **Phản biện** · {reason}")
        parts = z["components"]
        lines.append(f"- Điểm cấu trúc {parts['structure']}, độ mới {parts['freshness']}, "
                     f"hội tụ {parts['confluence']}, khoảng cách {parts['proximity']}, "
                     f"phản biện {parts['conflict']}.")
    if report["legs"]:
        lines += ["", "## Fibonacci hồi · Kết quả sàng lọc", "",
                  "| Khung | Tỷ lệ | Mốc | Kết quả |", "|---|---:|---:|---|"]
        for z in report["audit"]:
            for eid in z["seed_ids"]:
                e = report["evidence"][eid]
                if e["kind"] != "retracement":
                    continue
                status = {"partial": "Thiếu lịch sử H1", "wrong_side": "Giá đã qua vùng khi kiểm tra",
                          "broken": f"H1 phá biên lúc {str(z['broken_at'])[:16]} UTC",
                          "far": "Xa", "near": "Gần"}[z["state"]]
                if z in report["zones"]:
                    status += f" · {fmt(z['low'])}–{fmt(z['high'])}"
                elif z["state"] in ("near", "far"):
                    status += " · ngoài danh sách xếp hạng"
                lines.append(f"| {e['timeframe']} | {e['details']['ratio']} | {fmt(e['low'])} | {status} |")
        lines += ["", "## Đối chiếu các mốc ngoài Swing", "",
                  "Các mức tính từ hai neo, gồm cả mốc xa hoặc đã bị phá. Chỉ bảng trên dùng để xếp hạng.",
                  "", "| Khung | Trên đỉnh B | Dưới đáy E |", "|---|---|---|"]
        for tf in report["legs"]:
            levels = [e for e in report["evidence"].values()
                      if e["timeframe"] == tf and e["kind"] in ("offset", "extension")]
            cells = []
            for role in ("resistance", "support"):
                cells.append(" · ".join(
                    f"{e['details']['ratio']} {'ATR' if e['kind']=='offset' else 'Ext'} = {fmt(e['low'])}"
                    for e in levels if e["role"] == role))
            lines.append(f"| {tf} | {cells[0]} | {cells[1]} |")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    args = parser.parse_args()
    report = build_map(json.loads(args.snapshot.read_text(encoding="utf8")))
    folder = ROOT / "var/market-analyst-zones"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / stable_id("map-", report)
    target.with_suffix(".json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")
    target.with_suffix(".md").write_text(markdown(report), encoding="utf8")
    print(target.with_suffix(".md"))


if __name__ == "__main__":
    main()
