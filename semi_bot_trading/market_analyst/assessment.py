"""Blind scorecards, DEV observation metrics and conservative release decision."""
import json
import os
from datetime import UTC, datetime, timedelta
from statistics import mean, median

from . import journal as j, schedule
from .controls import flags, halted
from .evaluation import PANEL, REPEATS, fingerprint
from .snapshot import parse


def ready_cases(db):
    return db.execute("""SELECT c.id,c.ordering FROM analyst_cases c WHERE
        (SELECT count(DISTINCT role) FROM analyst_calls WHERE sample=c.id
         AND status='ok' AND role IN ('B','chief'))=2 ORDER BY c.id""").fetchall()


def blind(db, reader):
    for case in ready_cases(db):
        sample = case["id"]
        voted = {r[0] for r in db.execute("SELECT variant FROM analyst_scores WHERE sample=? AND reader=?",
                                         (sample,reader))}
        for i,method in enumerate(case["ordering"]):
            if method in voted:
                continue
            row = db.execute("SELECT * FROM analyst_cases WHERE id=?",(sample,)).fetchone()
            data = json.loads(row["packet"])
            view = row["baseline"] if method=="A" else db.execute(
                "SELECT card FROM analyst_calls WHERE sample=? AND role=? AND status='ok'",
                (sample,"B" if method=="B" else "chief")).fetchone()[0]
            return dict(sample=sample,position=i+1,card=json.loads(view),chart=json.loads(row["chart"]),
                        missing=data["missing"],price=data["price"],source=data["source"])
    return None


def observe(db, now):
    study = db.execute("SELECT * FROM analyst_study").fetchone()
    if not study:
        return [],0
    start = parse(study["started"])
    slots = schedule.slots(start,now,schedule.calendar())
    observations = []
    missed = 0
    for due,key,closed in slots:
        if closed or now < due+timedelta(minutes=10):
            continue
        row = db.execute("""SELECT r.id,r.as_of,b.published,r.metadata FROM analyst_slots s
            JOIN runs r ON r.id=s.run_id JOIN briefings b ON b.id=r.id
            WHERE s.slot=? AND r.source=? AND r.mode='current' AND r.status='published'""",
            (key,schedule.SOURCE)).fetchone()
        if not row or parse(row["published"])<start or json.loads(row["metadata"] or "{}").get("version")!=study["version"]:
            missed += 1
            continue
        delay = (parse(row["published"])-due).total_seconds()
        observations.append(dict(id=row["id"],as_of=row["as_of"],day=key.split("/")[-2],
                                 delay=delay,ontime=0<=delay<=600))
    return observations,missed


def earlier(db):
    return [dict(id=r[0],as_of=r[1],previous=True) for r in db.execute(
        "SELECT id,as_of FROM analyst_previous_observations ORDER BY as_of DESC")]


def record(db, reader, body, now):
    if body.position is not None:
        current = blind(db,reader)
        if not current or (body.sample,body.position)!=(current["sample"],current["position"]):
            raise ValueError("Scorecard unavailable or already scored")
        variant = db.execute("SELECT ordering FROM analyst_cases WHERE id=?",(body.sample,)).fetchone()[0][body.position-1]
    else:
        if body.sample not in {r["id"] for r in observe(db,now)[0]+earlier(db)}:
            raise ValueError("Expected a published observation")
        variant = "observation"
    db.execute("INSERT INTO analyst_scores VALUES(?,?,?,?,?,?,?,?)",
               (reader,body.sample,variant,j.encode(body.points),body.seconds,int(body.critical),body.comment,now.isoformat()))


def stability(calls):
    groups = {}
    for row in calls:
        if row["status"]=="ok" and row["role"] in ("B",*REPEATS):
            groups.setdefault(row["sample"],{})[row["role"]] = row
    checks = []
    for sample,items in groups.items():
        if len(items)!=3:
            continue
        if len({x["input_hash"] for x in items.values()})!=1:
            raise ValueError("Inconsistent stability inputs")
        cards = [json.loads(items[k]["card"]) for k in ("B",*REPEATS)]
        priorities = [[z["name"] for z in c["zones"]] for c in cards]
        reasons = [[(s["thesis"],s["counter"]) for s in c["scenarios"]] for c in cards]
        directions = [sorted((s["zone"],s["direction"]) for s in c["scenarios"]) for c in cards]
        checks.append(dict(sample=sample,priority_changed=priorities[1:]!=priorities[:2],
                           reason_changed=reasons[1:]!=reasons[:2],direction_changed=directions[1:]!=directions[:2]))
    return checks


def summary(db, reader, now):
    study = db.execute("SELECT * FROM analyst_study").fetchone()
    calls = db.execute("SELECT * FROM analyst_calls ORDER BY id").fetchall()
    scores = db.execute("SELECT * FROM analyst_scores WHERE reader=?",(reader,)).fetchall()
    sets, ratings, timed = {},[],[]
    observations, missed = observe(db,now)
    eligible = {o["id"] for o in observations}
    for row in scores:
        value = mean(json.loads(row["points"]))
        if row["variant"]=="observation":
            if row["sample"] in eligible:
                ratings.append(value)
                if db.execute("SELECT 1 FROM scenarios WHERE briefing_id=?",(row["sample"],)).fetchone():
                    timed.append(row["seconds"])
        else:
            sets.setdefault(row["sample"],{})[row["variant"]] = value
    paired = [s for s in sets.values() if len(s)==3]
    means = {k:mean(s[k] for s in paired) for k in "ABC"} if len(paired)==8 else {}
    checks = stability(calls)
    days = len({o["day"] for o in observations})
    due = len(observations)+missed
    ontime = sum(o["ontime"] for o in observations)
    changed = bool(study and study["version"]!=fingerprint()[0])
    reasons = []
    if halted(db):
        reasons.append("Có lỗi nghiêm trọng, đã khóa công bố.")
    if not study or changed:
        reasons.append("Phương pháp chưa đóng băng hoặc đã thay đổi.")
    if not means:
        reasons.append("Chưa đủ tám bộ so sánh mù.")
    if days<10 or len(eligible)<20 or len(ratings)<20:
        reasons.append("Cần mười ngày có báo cáo và hai mươi báo cáo theo lịch đã chấm.")
    if not due or ontime/due<0.9:
        reasons.append("Chưa đạt tỷ lệ đúng lịch 90%.")
    if not ratings or mean(ratings)<4:
        reasons.append("Điểm hữu ích chưa đạt 4/5.")
    if not timed or median(timed)>120:
        reasons.append("Chưa xác nhận trung vị thời gian đọc tối đa hai phút.")
    if len(checks)!=5 or any(c["direction_changed"] for c in checks):
        reasons.append("Chưa đủ năm lần đối chiếu ổn định hoặc cần điều tra thay đổi hướng.")
    c_runs = [r for r in calls if r["role"] in (*PANEL,"chief")]
    cost_ok = len(c_runs)==32 and all(r["status"]=="ok" for r in c_runs)
    latency_ok = cost_ok and all(sum(r["seconds"] for r in c_runs if r["sample"]==s)<=600 for s in sets)
    # Four calls per session cannot fit three daily slots within a six-call limit.
    c_fit = cost_ok and latency_ok and 4*len(schedule.ZONES)<=schedule.runner.DAILY
    choice = None
    if means:
        choice = "A" if means["B"]<=means["A"] else "C" if means["C"]-means["B"]>=0.5 and c_fit else "B"
        if choice=="A":
            reasons.append("B chưa vượt A. Giữ bản đồ Python và xem lại phương pháp.")
    rated = {r["sample"] for r in scores if r["variant"]=="observation"}
    outcomes = {}
    views = 0
    milestones = {"testing":0,"confirmed":0}
    if eligible:
        for row in db.execute("SELECT id,briefing_id,state,gap FROM scenarios"):
            if row["briefing_id"] in eligible:
                key = "incomplete" if row["gap"] else row["state"]
                outcomes[key] = outcomes.get(key,0)+1
                if not row["gap"]:
                    for event in db.execute("SELECT DISTINCT kind FROM scenario_events WHERE scenario_id=?",(row["id"],)):
                        if event[0] in milestones:
                            milestones[event[0]] += 1
        views = sum(r[0] in eligible for r in db.execute("SELECT briefing_id FROM analyst_views"))
    previous_ids = {o["id"] for o in earlier(db)}
    previous_views = sum(r[0] in previous_ids for r in db.execute("SELECT briefing_id FROM analyst_views"))
    previous_confirmed = db.execute("""SELECT count(DISTINCT s.id) FROM scenarios s
        JOIN analyst_previous_observations p ON p.id=s.briefing_id
        JOIN scenario_events e ON e.scenario_id=s.id WHERE e.kind='confirmed'""").fetchone()[0]
    return dict(previous_views=previous_views,previous_count=len(previous_ids),previous_rated=len(previous_ids & rated),
                previous_confirmed=previous_confirmed,version=study["version"][:12] if study else None,started=study["started"] if study else None,
                changed=changed,controls=flags(),halted=halted(db),cases=db.execute("SELECT count(*) FROM analyst_cases").fetchone()[0],
                ready=len(ready_cases(db)),paired=len(paired),means=means,choice=choice,
                checks=checks,days=days,valid=len(eligible),due=due,ontime=ontime,rated=len(ratings),
                score=mean(ratings) if ratings else None,median_seconds=median(timed) if timed else None,
                calls=len(calls),successful=sum(c["status"]=="ok" for c in calls),
                failed=sum(c["status"]=="failed" for c in calls),c_fits=c_fit,
                observations=[r for r in observations+earlier(db) if r["id"] not in rated],
                outcomes=outcomes,milestones=milestones,views=views,blockers=reasons,live=False)


def write_report(db):
    readers = [r[0] for r in db.execute("SELECT DISTINCT reader FROM analyst_scores")] or [""]
    now = datetime.now(UTC)
    reports = [summary(db,reader,now) for reader in readers]
    lines = ["# Nghiệm thu Phase 8 · DEV", "", "Cập nhật "+now.isoformat(),
             "", "LIVE chỉ đọc báo cáo và gửi phản hồi vào nhật ký AI. Macro chưa có nguồn. Chi phí tiền tệ chưa có dữ liệu từ CLI.",
             "C cần 12 lượt cho ba phiên mỗi ngày, vượt giới hạn 6 lượt. Độ trễ C là tổng thời gian xử lý bốn cuộc gọi, không gồm thời gian chờ lịch thử.", ""]
    for index,r in enumerate(reports,1):
        lines.extend([f"## Phiếu {index} · {r['version']}", "",
                      f"- Bộ so sánh mù đã chấm {r['paired']}/8. Mẫu ổn định {len(r['checks'])}/5.",
                      f"- Cuộc gọi thành công {r['successful']}/50. Lỗi {r['failed']}.",
                      f"- Quan sát {r['days']}/10 ngày, {r['valid']} bản hợp lệ. Đúng giờ {r['ontime']}/{r['due']}.",
                      f"- Đã chấm {r['rated']}/20. Điểm {r['score'] or 'chưa có'}. Trung vị đọc {r['median_seconds'] or 'chưa có'} giây.",
                      f"- Phương án đề xuất {r['choice'] or 'chưa chọn'}. {r['means'] or ''}",
                      f"- Tách riêng phiên bản cũ · {r['previous_count']} bản, {r['previous_views']} lượt xem vùng, {r['previous_rated']} đã chấm, {r['previous_confirmed']} kịch bản từng xác nhận sau khi tính lại.",
                      f"- Đã chạm vùng {r['milestones']['testing']}. Từng xác nhận {r['milestones']['confirmed']}.",
                      f"- Lượt xem vùng {r['views']}. Trạng thái kịch bản {r['outcomes'] or 'chưa có'}.",
                      *["- "+s for s in r["blockers"]], ""])
    folder = j.ROOT/"var/market-analyst-phase8"
    folder.mkdir(exist_ok=True)
    target = folder/"acceptance.md"
    metrics = [dict(r) for r in db.execute("""SELECT sample,role,attempt,status,started,finished,model,
                seconds,usage,error,input_hash FROM analyst_calls ORDER BY id""")]
    daily = {}
    for row in metrics:
        day = parse(row["started"]).astimezone(schedule.VN).date().isoformat()
        stats = daily.setdefault(day,dict(attempts=0,seconds=0,errors={},tokens={}))
        stats["attempts"] += 1
        stats["seconds"] += row["seconds"] or 0
        if row["error"]:
            errors = stats["errors"]
            errors[row["error"]] = errors.get(row["error"],0)+1
        row["usage"] = json.loads(row["usage"] or "null")
        for key,value in (row["usage"] or {}).items():
            if isinstance(value,int):
                stats["tokens"][key] = stats["tokens"].get(key,0)+value
    for name,content in [(target,"\n".join(lines)),(folder/"metrics.json",j.encode(dict(reports=reports,calls=metrics,study_daily=daily)))]:
        tmp = name.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(content,encoding="utf8")
        tmp.replace(name)
    return target
