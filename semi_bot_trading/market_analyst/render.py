"""Render only the checked report and the catalog that produced it."""
from zoneinfo import ZoneInfo

from .evidence import fmt
from .schemas import Briefing
from .snapshot import parse


def local(t):
    return t.astimezone(ZoneInfo("Asia/Ho_Chi_Minh")).strftime("%d/%m/%Y %H:%M")


def markdown(item):
    b = Briefing.model_validate(item["briefing"])
    a, p = item["analysis"], item["packet"]
    levels = b.levels
    warnings = {"macro": "chưa có tin vĩ mô", "H1.gaps": "H1 có khoảng nghỉ",
                "M15.gaps": "M15 có khoảng nghỉ", "H4": "thiếu H4", "D1": "thiếu D1",
                "previous_broker_day": "thiếu profile phiên trước",
                "current_broker_day": "thiếu profile phiên hiện tại",
                "previous_day": "thiếu biên ngày trước", "previous_week": "thiếu biên tuần trước"}
    for tf in ("M15","H1","H4","D1"):
        warnings[tf+".gaps"] = tf+" có khoảng nghỉ chưa xác minh"
        warnings[tf+".ema200"] = tf+" chưa đủ 200 nến liên tục"
    gaps = [warnings.get(k, k) for k in b.missing if not (k.endswith(".ema200") and k.split(".")[0] in b.missing)]
    lines = ["# XAUUSD · Báo cáo nghiên cứu", "",
             f"**{'Replay' if b.replay else item.get('environment', 'DEV')} · {local(b.as_of_utc)} giờ Việt Nam** · {item['source']} · M15 đóng {fmt(p['price'])}",
             f"Lập lúc {local(b.generated_at_utc)} giờ Việt Nam." + (" Các điều kiện chỉ áp dụng tại mốc lịch sử." if b.replay else ""),
             "", "Giới hạn dữ liệu — " + ", ".join(gaps or ["Không có"]), "",
             "## Tổng quan", "", b.summary, ""]
    from .skill_v2 import review
    extra=review(item)
    if extra:
        lines += ["**Căn cứ** · " + " / ".join(extra["summary"]), ""]
        if extra["events"]:
            lines += ["## Diễn biến từ bản trước",""]
            if extra["partial"]: lines += ["Chuỗi nến không liên tục. Chỉ liệt kê mốc quan sát được.",""]
            for event in extra["events"]:
                lines.append("- " + local(parse(event["at"])) + " VN · " + event["label"])
            lines.append("")
        for key,note in extra["notes"].items():
            zone=p["zones"][key]
            lines += [f"### {key} · {fmt(zone['low'])}–{fmt(zone['high'])}", "", note["why"], "",
                      " / ".join(note["basis"]), "", "**Phản biện** · "+note["weakness"],note["challenge"],""]
            if note["shared"]: lines += ["Có mốc chung nguồn, không tính là xác nhận độc lập.",""]
    aliases = {z.id: z.display_id or z.id for z in b.zones}
    for zid in b.priority_zone_ids:
        area = p["zones"][aliases[zid]]
        lines += [f"**Vùng ưu tiên {aliases[zid]} · {fmt(area['low'])}–{fmt(area['high'])}**", ""]
    lines += ["**Thay đổi** — " + b.change, "",
             f"**Chờ quan sát** — {b.wait_for}", "", f"**Đánh giá lại** — {b.reconsider_if}",
             "", "## Hai góc nhìn", "", "**Khả năng tăng** — " + a["bull"], "",
             "**Khả năng giảm** — " + a["bear"], "", "## Bản đồ giá", "",
             "| Vùng | Biên | Vai trò | Cơ sở |", "|---|---|---|---|"]
    for z in b.zones:
        role = "Hỗ trợ" if p["zones"][aliases[z.id]]["role"] == "support" else "Kháng cự"
        star = "★ " if z.id in b.priority_zone_ids else ""
        reason = " · ".join(b.evidence[e].split(" · ")[0] for e in z.evidence_ids)
        lines.append(f"| {star}{aliases[z.id]} | {fmt(z.low)}–{fmt(z.high)} | {role} | {reason} |")
    lines.extend(["", "## Kịch bản có điều kiện", ""])
    if not b.scenarios:
        lines.extend(["Chưa có kịch bản đủ cơ sở để theo dõi.", ""])
    for i, s in enumerate(b.scenarios, 1):
        opt = p["choices"][s.display_id or s.id]
        kind = "Phản ứng" if opt["kind"] == "rejection" else "Phá vùng"
        up = s.confirm.op == "close_above"
        expiry = f"Dự kiến hết hạn sau {s.horizon_m15} nến M15 lúc" if s.horizon_m15 else "Hết hạn"
        lines.extend([f"### {i}. {kind} tại {aliases[s.zone_id]} · {'tăng' if up else 'giảm'}", "",
                      s.thesis, "", f"- Cơ sở · {b.evidence[s.supporting_evidence[0]]}",
                      f"- Phản biện · {s.counterargument} ({b.evidence[s.counter_evidence[0]]})",
                      *([f"- Dấu hiệu phân biệt · {extra['watch'][s.display_id]}"] if extra else []),
                      f"- Sau khi M15 chạm {aliases[s.zone_id]}, chờ {s.confirm.tf} đóng "
                      f"{'trên' if up else 'dưới'} {fmt(levels[s.confirm.ref])}.",
                      f"- Sau khi chạm vùng, vô hiệu nếu H1 đóng {'dưới' if up else 'trên'} {fmt(levels[s.invalidate.ref])}.",
                      f"- Mốc đối chiếu · {fmt(levels[s.objective_ids[0]])} ({opt['target_zone']}). "
                      f"{expiry} {local(s.expires_at_utc)} giờ Việt Nam.", ""])
    lines.extend(["## Nguồn", "", "Thời điểm nến nguồn bên dưới theo UTC."])
    for tf, leg in p["legs"].items():
        start, end = leg["anchors"]
        lines.append(f"- {tf} · {fmt(start['price'])} ({start['time'][:16]}) → "
                     f"{fmt(end['price'])} ({end['time'][:16]}), ATR {leg['atr']:.3f}")
    for name, profile in p["tick_volume"].items():
        session = "phiên trước" if name == "previous_broker_day" else "phiên hiện tại"
        lines.append(f"- Tick volume {session} · POC {profile['poc']:.3f}, "
                     f"VAH {profile['vah']:.3f}, VAL {profile['val']:.3f}")
    if p["previous"]:
        lines.append(f"- Báo cáo trước · {local(parse(p['previous']['as_of']))} giờ Việt Nam")
    return "\n".join(lines) + "\n"
