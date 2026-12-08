from contextlib import closing
from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
import json
import math
from pathlib import Path
import tomllib
from typing import Literal
from uuid import uuid4

from fastapi import Depends, HTTPException, Query
from fastapi.responses import HTMLResponse
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from .backtest import persist_backtest_result
from .api_models import ChartDrawingCreateRequest
from .backtest_report import render_backtest_html
from .db import connect, init_db
from .line_reaction import LineConfig, PLAYBOOK, dt
from .line_reaction_backtest import SimulationOptions, SwingLineSettings, run_line_reaction_backtest
from .line_reaction_replay import project_backtest_lines
from .replay_chart import build_realtime_replay_payload
from .trading_sessions import session_catalog_api
from .volume_profile import (
    VOLUME_PROFILE_SESSION_LOOKBACK_BARS, VolumeProfileError, broker_day_session_opens,
    calculate_fixed_range_profile, instrument_tick_size, previous_broker_day_range,
)

MAX_REPLAY_STEPS = 10_000
PRACTICE_PRICING_VERSION = 2


class StartReplay(BaseModel):
    start: AwareDatetime


class ChangeReplay(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    revision: int = Field(ge=0)
    kind: Literal["add", "draft", "save", "arm", "move", "extend", "cancel", "next", "finish"]
    line_id: str | None = Field(default=None, max_length=80)
    direction: Literal["long", "short"] | None = None
    price: float | None = Field(default=None, gt=0)
    hours: float | None = Field(default=None, gt=0, le=168)
    visual_start: AwareDatetime | None = None
    visual_end: AwareDatetime | None = None
    config: LineConfig | None = None
    reason: str = Field(default="", max_length=300)

    @model_validator(mode="after")
    def validate_action(self):
        if self.kind in {"add", "draft"} and (self.direction is None or self.price is None):
            raise ValueError("Select a direction and price")
        if self.kind in {"save", "arm", "move", "extend", "cancel"} and not self.line_id:
            raise ValueError("Select a Line")
        if self.kind == "move" and self.price is None:
            raise ValueError("Choose a new price")
        if self.kind == "extend" and self.hours is None:
            raise ValueError("Enter the hours to add")
        if self.kind == "draft" and (self.visual_start is None or self.visual_end is None):
            raise ValueError("Choose both Line endpoints")
        if self.kind == "save" and (self.config is None or self.price is None or self.visual_end is None):
            raise ValueError("Set the Line price, configuration and expiry")
        if self.config is not None:
            self.config.validate_stop_limits()
        if self.config is not None and (self.config.target_mode != "fixed_rr" or self.config.partial_enabled):
            raise ValueError("Practice uses Fixed RR and has partial/BE disabled")
        return self


class PracticeDrawing(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    revision: int = Field(ge=0)
    id: str | None = Field(default=None, max_length=80)
    drawing: ChartDrawingCreateRequest | None = None


def practice_drawings(session, cursor):
    drawings = {}
    for action in json.loads(session["actions_json"]):
        if action["at"] > cursor:
            continue
        if action["kind"] == "drawing_save":
            drawings[action["drawing"]["id"]] = action["drawing"]
        elif action["kind"] == "drawing_delete":
            drawings.pop(action["id"], None)
    return drawings


def load_manual_profile(path, app_config):
    with path.open("rb") as file:
        data = tomllib.load(file)
    options = SimulationOptions(**{
        "spread": app_config.backtest.spread, "execution_timeframe": "M15", **data.get("execution", {}),
    })
    line_config = LineConfig.model_validate({
        "recovery_mode": "session_price", "risk_reward": 2.5, **data.get("line", {}),
    })
    if line_config.target_mode != "fixed_rr" or line_config.partial_enabled:
        raise ValueError("Manual Replay requires fixed RR with partial/BE disabled")
    line_config.validate_stop_limits()
    swing = SwingLineSettings.model_validate(data.get("swing", {}))
    return {"execution": asdict(options), "line": line_config.model_dump(mode="json"), "expiry_hours": swing.expiry_hours}


def require_practice_pricing_upgrade(session):
    if not session["finished"] and json.loads(session["profile_json"]).get("pricing_version") != PRACTICE_PRICING_VERSION:
        raise HTTPException(409, "Phiên này dùng quy tắc đặt lệnh cũ. Nâng cấp để tính lại giao dịch theo quy tắc mới.")


def pin_practice_pricing(conn, symbol, profile):
    profile["pricing_version"] = PRACTICE_PRICING_VERSION
    if profile["execution"].get("price_tick_size") is None:
        profile["execution"]["price_tick_size"] = instrument_tick_size(conn, symbol)[0]


def simulate_session(conn, config, session):
    profile = json.loads(session["profile_json"])
    return run_line_reaction_backtest(
        conn, config, session["symbol"], MAX_REPLAY_STEPS, SimulationOptions(**profile["execution"]),
        LineConfig.model_validate(profile["line"]),
        start=(dt(session["started_at"]) - timedelta(microseconds=1)).isoformat(), end=session["cursor_at"],
        line_source="manual-replay", manual_actions=json.loads(session["actions_json"]),
        swing_settings=SwingLineSettings(
            expiry_hours=profile["expiry_hours"], overlap_atr=0, breakout_atr=0, breakout_closes=0,
        ),
    )


def draft_trades(run_id, result, events):
    def trade_payload(identifier, line, direction, kind, entry, stop, target, qty, opened, **fields):
        return {
            "id": identifier, "trade_idea_id": "", "account_label": "Replay", "playbook": PLAYBOOK,
            "direction": direction, "side": "buy" if direction == "long" else "sell", "order_type": kind,
            "entry_price": entry, "stop_loss": stop, "take_profit": [target], "quantity": qty,
            "opened_at": opened, "closed_at": None, "close_price": None, "pnl": None, "pnl_r": None,
            "hidden_on_chart": False, "status": "filled", "source": "backtest",
            "metadata": {"run_id": run_id, "line_id": line}, **fields,
        }

    trades = [
        trade_payload(
            f"backtest-order-{run_id}-{i:05d}", trade.setup_id, trade.direction,
            trade.metadata.get("order_type", "market"), trade.entry_price, trade.stop_loss, trade.take_profit,
            trade.metadata["quantity"], trade.entry_time, closed_at=trade.exit_time, close_price=trade.exit_price,
            pnl=trade.metadata["pnl"], pnl_r=trade.pnl_r,
            status={"stop_loss": "stopped", "take_profit": "target_hit"}.get(trade.status, trade.status),
        )
        for i, trade in enumerate(result.trades, 1)
    ]
    if result.diagnostics["open_at_end"]:
        fill = next(event for event in reversed(events) if event["event"] == "filled")
        sent = next(event for event in reversed(events) if event["line_id"] == fill["line_id"] and event["event"] == "sent")
        trades.append(trade_payload(
            f"backtest-order-{run_id}-{len(trades) + 1:05d}", fill["line_id"], fill["direction"],
            sent["order_type"], fill["entry"], sent["sl"], sent["tp"], sent["quantity"], fill["at"],
        ))
    return trades


def session_snapshot(session, result, events):
    trades = draft_trades(session["id"], result, events)
    return {
        "id": session["id"], "symbol": session["symbol"], "started_at": session["started_at"],
        "cursor_at": session["cursor_at"], "revision": session["revision"], "finished": bool(session["finished"]),
        "run_id": session["run_id"], "default_expiry_hours": json.loads(session["profile_json"])["expiry_hours"],
        "lines": project_backtest_lines(events, session["started_at"], session["cursor_at"], trades),
        "default_config": LineConfig.model_validate(json.loads(session["profile_json"])["line"]).model_dump(mode="json"),
        "line_sessions": session_catalog_api(),
        "trades": trades, "closed_count": len(result.trades), "total_r": sum(trade.pnl_r for trade in result.trades),
        "open_at_end": result.diagnostics["open_at_end"], "pending_at_end": result.diagnostics["pending_at_end"],
    }


def replay_profile_drawing(conn, symbol, timeframe, cursor, kind):
    rows = list(reversed(conn.execute(
        """SELECT open_time, close_time FROM candles WHERE symbol=? AND timeframe='M1' AND close_time<=?
           ORDER BY open_time DESC LIMIT ?""", (symbol, cursor, VOLUME_PROFILE_SESSION_LOOKBACK_BARS),
    ).fetchall()))
    boundaries = broker_day_session_opens(rows)
    if not boundaries:
        raise VolumeProfileError("Thiếu dữ liệu M1 để xác định phiên tại mốc Replay")
    end = dt(cursor)
    if end - dt(rows[-1]["close_time"]) >= timedelta(minutes=30):
        raise VolumeProfileError("Không có dữ liệu M1 mới tại mốc Replay")
    start = boundaries[-1].replace(minute=0, second=0, microsecond=0)
    if kind == "prev":
        prev = previous_broker_day_range(rows, boundaries)
        if prev is None:
            raise VolumeProfileError("Phiên trước chưa có đủ dữ liệu M1")
        start, end, _ = prev
    profile = calculate_fixed_range_profile(conn, symbol=symbol, start=start, end=end, closed_as_of=dt(cursor))
    anchors = [{"time": start.isoformat(), "price": profile["profile_low"]},
               {"time": end.isoformat(), "price": profile["profile_high"]}]
    return {
        "id": f"replay-profile-{kind}", "symbol": symbol, "drawing_type": "volume_profile_fixed_range",
        "origin_timeframe": timeframe, "visible_timeframes": [timeframe], "anchors": anchors,
        "properties": profile["settings"], "locked": True, "hidden": False, "revision": 0,
        "content": None, "created_by": "replay", "created_at": cursor, "updated_at": cursor,
        "volume_profile": profile,
    }


def install_manual_replay_routes(app, config, config_path, require_auth):
    prefix = "/api/replay/manual-lines"
    profile_path = Path(config_path).resolve().with_name("line-reaction-backtest.toml")

    def get_session(conn, session_id, owner):
        session = conn.execute("SELECT * FROM manual_line_replays WHERE id=? AND owner=?",
                               (session_id, owner)).fetchone()
        if session is None:
            raise HTTPException(404, "Không tìm thấy phiên Manual Replay")
        return dict(session)

    @app.get(prefix)
    def list_practice_sessions(owner: str = Depends(require_auth)):
        with closing(connect(config.database)) as conn, conn:
            init_db(conn)
            return {"sessions": [dict(row) for row in conn.execute(
                """SELECT id, symbol, started_at, cursor_at, finished,
                          (finished = 0 AND COALESCE(json_extract(profile_json, '$.pricing_version'), 0) != ?) AS needs_upgrade
                   FROM manual_line_replays WHERE owner=? ORDER BY rowid DESC LIMIT 100""",
                (PRACTICE_PRICING_VERSION, owner),
            )]}

    @app.post(prefix)
    def start_manual_replay(body: StartReplay, owner: str = Depends(require_auth)):
        with closing(connect(config.database)) as conn, conn:
            init_db(conn)
            start = conn.execute(
                """SELECT max(close_time) FROM candles WHERE symbol=? AND timeframe='M15' AND close_time<=?""",
                (config.symbol, min(body.start.astimezone(UTC), datetime.now(UTC)).isoformat()),
            ).fetchone()[0]
            if start is None:
                raise HTTPException(422, "Không có nến M15 đã đóng trước mốc này")
            try:
                profile = load_manual_profile(profile_path, config)
                pin_practice_pricing(conn, config.symbol, profile)
            except (OSError, ValueError, TypeError) as exc:
                raise HTTPException(422, f"Không đọc được profile backtest {profile_path.name}: {exc}") from exc
            identifier = f"manual-replay-{uuid4().hex}"
            conn.execute("""INSERT INTO manual_line_replays(id,owner,symbol,started_at,cursor_at,profile_json)
                            VALUES (?,?,?,?,?,?)""",
                         (identifier, owner, config.symbol, start, start, json.dumps(profile)))
            session = get_session(conn, identifier, owner)
            return session_snapshot(session, *simulate_session(conn, config, session))

    @app.get(prefix + "/{session_id}")
    def read_manual_replay(session_id: str, owner: str = Depends(require_auth)):
        with closing(connect(config.database)) as conn, conn:
            init_db(conn)
            conn.execute("BEGIN")
            session = get_session(conn, session_id, owner)
            if session["finished"]:
                snapshot = json.loads(session["final_snapshot_json"])
                return {**snapshot, "run_id": session["run_id"]}
            require_practice_pricing_upgrade(session)
            return session_snapshot(session, *simulate_session(conn, config, session))

    @app.post(prefix + "/{session_id}/upgrade")
    def upgrade_practice_pricing(session_id: str, owner: str = Depends(require_auth)):
        with closing(connect(config.database)) as conn, conn:
            init_db(conn)
            conn.execute("BEGIN IMMEDIATE")
            session = get_session(conn, session_id, owner)
            if session["finished"]:
                raise HTTPException(409, "Kết quả của phiên đã kết thúc đã được lưu.")
            profile = json.loads(session["profile_json"])
            if profile.get("pricing_version") != PRACTICE_PRICING_VERSION:
                pin_practice_pricing(conn, session["symbol"], profile)
                session["profile_json"] = json.dumps(profile)
                session["revision"] += 1
                conn.execute("UPDATE manual_line_replays SET profile_json=?, revision=? WHERE id=?",
                             (session["profile_json"], session["revision"], session_id))
            try:
                return session_snapshot(session, *simulate_session(conn, config, session))
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc

    @app.post(prefix + "/{session_id}/actions")
    def apply_replay_action(session_id: str, body: ChangeReplay, owner: str = Depends(require_auth)):
        with closing(connect(config.database)) as conn, conn:
            init_db(conn)
            conn.execute("BEGIN IMMEDIATE")
            session = get_session(conn, session_id, owner)
            require_practice_pricing_upgrade(session)
            if session["finished"] or session["revision"] != body.revision:
                raise HTTPException(409, "Phiên đã thay đổi. Tải lại trạng thái trước khi tiếp tục.")
            actions = json.loads(session["actions_json"])
            if body.kind == "next":
                cursor = conn.execute(
                    """SELECT min(close_time) FROM candles
                       WHERE symbol=? AND timeframe='M15' AND close_time>? AND close_time<=?""",
                    (session["symbol"], session["cursor_at"], datetime.now(UTC).isoformat()),
                ).fetchone()[0]
                if cursor is None:
                    raise HTTPException(409, "Đã tới nến M15 cuối cùng trong dữ liệu")
                steps = conn.execute(
                    """SELECT count(*) FROM candles WHERE symbol=? AND timeframe='M15'
                       AND close_time>=? AND close_time<=?""", (session["symbol"], session["started_at"], cursor),
                ).fetchone()[0]
                if steps > MAX_REPLAY_STEPS:
                    raise HTTPException(409, "Phiên đã đạt giới hạn 10.000 nến M15")
                session["cursor_at"] = cursor
            elif body.kind != "finish":
                action = {**body.model_dump(mode="json", exclude={"revision"}, exclude_none=True), "at": session["cursor_at"]}
                for field in ("visual_start", "visual_end"):
                    if field in action:
                        action[field] = dt(action[field]).isoformat()
                if body.kind in {"add", "draft"}:
                    action.update(line_id=uuid4().hex, hours=body.hours or json.loads(session["profile_json"])["expiry_hours"])
                actions.append(action)
                session["actions_json"] = json.dumps(actions)
            try:
                result, events = simulate_session(conn, config, session)
            except ValueError as exc:
                raise HTTPException(409, str(exc)) from exc
            report = None
            if body.kind == "finish":
                identifier = session["id"]
                saved = replace(result, run_id=identifier, diagnostics={**result.diagnostics, "manual_decisions": actions})
                persist_backtest_result(conn, saved, MAX_REPLAY_STEPS, line_events=events, commit=False)
                report = render_backtest_html(saved)
                session.update(run_id=identifier, finished=1)
            session["revision"] += 1
            snapshot = session_snapshot(session, result, events)
            conn.execute("""UPDATE manual_line_replays SET cursor_at=?, actions_json=?, revision=?,
                            run_id=?, finished=?, report_html=?, final_snapshot_json=? WHERE id=?""",
                         (session["cursor_at"], session["actions_json"], session["revision"], session["run_id"],
                          session["finished"], report, json.dumps(snapshot) if session["finished"] else None, session_id))
            return snapshot

    @app.post(prefix + "/{session_id}/drawings")
    def change_practice_drawing(session_id: str, body: PracticeDrawing, owner: str = Depends(require_auth)):
        with closing(connect(config.database)) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            session = get_session(conn, session_id, owner)
            require_practice_pricing_upgrade(session)
            if session["finished"] or session["revision"] != body.revision:
                raise HTTPException(409, "Practice session changed. Reload before editing.")
            cursor = session["cursor_at"]
            existing = practice_drawings(session, cursor).get(body.id)
            if body.id is not None and existing is None:
                raise HTTPException(404, "Practice drawing not found")
            if body.drawing is None:
                if existing is None:
                    raise HTTPException(422, "Select a drawing")
                action = {"at": cursor, "kind": "drawing_delete", "id": body.id}
                drawing = None
            else:
                value = body.drawing
                anchor_count = {"fib_retracement": 2, "fib_extension": 3, "note": 1, "horizontal_line": 1}
                if value.drawing_type not in anchor_count or len(value.anchors) != anchor_count[value.drawing_type]:
                    raise HTTPException(422, "Unsupported Practice drawing or anchor count")
                for anchor in value.anchors:
                    try:
                        stamp = datetime.fromisoformat(anchor.time.replace("Z", "+00:00"))
                        if stamp.tzinfo is None or stamp > dt(cursor) or not math.isfinite(anchor.price):
                            raise ValueError()
                    except ValueError as exc:
                        raise HTTPException(422, "Choose drawing anchors at or before the Replay cursor") from exc
                drawing = {
                    **value.model_dump(mode="json"), "id": body.id or uuid4().hex, "symbol": session["symbol"],
                    "created_by": owner, "created_at": existing["created_at"] if existing else cursor,
                    "updated_at": cursor, "revision": existing["revision"] + 1 if existing else 1,
                }
                action = {"at": cursor, "kind": "drawing_save", "drawing": drawing}
            actions = json.loads(session["actions_json"])
            actions.append(action)
            revision = session["revision"] + 1
            conn.execute("UPDATE manual_line_replays SET actions_json=?, revision=? WHERE id=?",
                         (json.dumps(actions), revision, session_id))
            return {"drawing": drawing, "revision": revision}

    @app.get(prefix + "/{session_id}/chart")
    def manual_replay_chart(
        session_id: str,
        timeframe: Literal["M5", "M15", "H1"] = "H1",
        limit: int = Query(default=300, ge=50, le=1500),
        volume: Literal["today", "prev"] | None = None,
        review_at: AwareDatetime | None = None,
        owner: str = Depends(require_auth),
    ):
        with closing(connect(config.database)) as conn, conn:
            init_db(conn)
            conn.execute("BEGIN")
            session = get_session(conn, session_id, owner)
            require_practice_pricing_upgrade(session)
            cursor, symbol = session["cursor_at"], session["symbol"]
            if review_at is not None:
                cursor = review_at.astimezone(UTC).isoformat()
                if not session["finished"] or not session["started_at"] <= cursor <= session["cursor_at"]:
                    raise HTTPException(409, "Chỉ tua lại trong phạm vi phiên đã kết thúc")
                if conn.execute("SELECT 1 FROM candles WHERE symbol=? AND timeframe='M15' AND close_time=?",
                                (symbol, cursor)).fetchone() is None:
                    raise HTTPException(422, "Mốc xem lại phải là thời điểm đóng nến M15")
            try:
                payload = build_realtime_replay_payload(
                    conn, config, symbol, timeframe, limit, (dt(cursor) - timedelta(days=120)).isoformat(), cursor,
                    include_human_zones=False, allowed_playbooks={PLAYBOOK}, manual_session=True,
                    backtest_run_id=session["run_id"] if review_at is not None else None,
                )
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
            payload["range"]["has_older"] = conn.execute(
                """SELECT 1 FROM candles WHERE symbol=? AND timeframe=? AND open_time<? LIMIT 1""",
                (symbol, timeframe, payload["range"]["start"]),
            ).fetchone() is not None
            drawings = [drawing for drawing in practice_drawings(session, cursor).values()
                        if timeframe in drawing["visible_timeframes"] and not drawing["hidden"]]
            volume_error = None
            if volume:
                try:
                    drawings.append(replay_profile_drawing(conn, symbol, timeframe, cursor, volume))
                except VolumeProfileError as exc:
                    volume_error = str(exc)
            previous_at = next_at = None
            if session["finished"]:
                previous_at, next_at = conn.execute(
                    """SELECT max(CASE WHEN close_time<? THEN close_time END),
                              min(CASE WHEN close_time>? THEN close_time END)
                       FROM candles WHERE symbol=? AND timeframe='M15' AND close_time>=? AND close_time<=?""",
                    (cursor, cursor, symbol, session["started_at"], session["cursor_at"]),
                ).fetchone()
            return {"payload": payload, "drawings": drawings, "volume_error": volume_error,
                    "previous_at": previous_at, "next_at": next_at}

    @app.get(prefix + "/{session_id}/report")
    def manual_replay_report(session_id: str, owner: str = Depends(require_auth)):
        with closing(connect(config.database)) as conn:
            init_db(conn)
            session = get_session(conn, session_id, owner)
            if not session["run_id"] or session["report_html"] is None:
                raise HTTPException(409, "Hãy kết thúc phiên để xuất báo cáo")
            return HTMLResponse(session["report_html"], headers={
                "Content-Disposition": f'attachment; filename="{session_id}.html"',
            })
