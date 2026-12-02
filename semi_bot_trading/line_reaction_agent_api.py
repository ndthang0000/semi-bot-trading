"""Scoped HTTP API for the Line Reaction agent."""

from contextlib import closing, contextmanager
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from hmac import compare_digest
import json
from math import isfinite
from pathlib import Path
import sqlite3
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Path as ApiPath, Query

from .line_reaction import LineConfig, LineCreate
from .line_reaction_agent_models import (
    ClosedCandleResponse, DemoLineArmRequest, LineDetails, LineDraftRequest, LineReactionContext,
    LineReactionFreshness, SnapshotFreshness,
)
from .line_reaction_api import create_line_draft as persist_line_draft, row_api
from .line_reaction_market_snapshot import market_features, session_profiles
from .trading_sessions import session_name
from .zones import CandleSlice, latest_atr


def snapshot_freshness(timestamp: str | None, now: datetime, max_age_seconds: int) -> SnapshotFreshness:
    if not timestamp:
        return SnapshotFreshness(status="missing", max_age_seconds=max_age_seconds)
    try:
        moment = datetime.fromisoformat(timestamp)
        if moment.utcoffset() is None:
            raise ValueError("Missing timezone")
        age = (now - moment).total_seconds()
    except (ValueError, OverflowError):
        return SnapshotFreshness(status="invalid", max_age_seconds=max_age_seconds)
    status = "future" if age < 0 else "stale" if age > max_age_seconds else "fresh"
    return SnapshotFreshness(status=status, age_seconds=round(age, 3), max_age_seconds=max_age_seconds)


@contextmanager
def read_snapshot(database: Path):
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("BEGIN")
        yield conn


def closed_candles(conn, symbol: str, timeframe: str, as_of: str, limit: int) -> list[dict]:
    rows = conn.execute(
        """SELECT open_time, close_time, open, high, low, close, volume FROM candles
           WHERE symbol=? AND timeframe=? AND close_time<=?
           ORDER BY open_time DESC LIMIT ?""",
        (symbol, timeframe, as_of, limit),
    ).fetchall()
    return [dict(row) for row in reversed(rows)]


def atr_data(candles: list[dict]) -> dict:
    slices = [CandleSlice(
        open_time=candle["open_time"], open=candle["open"], high=candle["high"],
        low=candle["low"], close=candle["close"],
    ) for candle in candles]
    value = latest_atr(slices, period=14)
    return {"value": value, "as_of": candles[-1]["close_time"] if candles else None}


def active_lines(conn, symbol: str, account: str, as_of: str) -> list[dict]:
    rows = conn.execute(
        """SELECT id, client_group_id, direction, price, status, armed_at, expires_at,
                  updated_at, config_json
           FROM line_reaction_plans
           WHERE symbol=? AND account_label=? AND removed_at IS NULL
             AND status IN ('draft','armed','executing','pending','open','cancel_requested',
                            'reconciliation_required')
             AND (expires_at>? OR status NOT IN ('draft','armed'))
           ORDER BY updated_at DESC, id LIMIT 21""",
        (symbol, account, as_of),
    ).fetchall()
    lines = []
    for row in rows:
        line = dict(row)
        line["config"] = LineConfig.model_validate_json(line.pop("config_json")).model_dump(mode="json")
        lines.append(line)
    return lines


def fresh_broker_exposure(control, now: datetime) -> dict | None:
    if not control or "broker_exposure_json" not in control.keys():
        return None
    exposure = json.loads(control["broker_exposure_json"] or "null")
    if exposure and snapshot_freshness(exposure.get("as_of_utc"), now, 60).status == "fresh":
        return exposure
    return None


def trade_records(conn, symbol: str, account: str, trade_id: str | None = None) -> list[dict]:
    scope = "AND o.status IN ('pending_fill','filled')"
    params = (symbol, account)
    if trade_id is not None:
        scope = """AND (o.id=? OR CAST(json_extract(o.metadata_json, '$.broker_position_id') AS TEXT)=?
                    OR CAST(json_extract(o.metadata_json, '$.broker_order_id') AS TEXT)=?)"""
        params += (trade_id, trade_id, trade_id)
    rows = conn.execute(
        f"""SELECT o.*, i.playbook FROM trade_orders o JOIN trade_ideas i ON i.id=o.trade_idea_id
            WHERE o.symbol=? AND o.account_label=? AND o.source='live' {scope} ORDER BY o.created_at, o.id""",
        params,
    ).fetchall()
    if not rows:
        return []
    control = conn.execute(
        "SELECT * FROM account_execution_controls WHERE account_label=?", (account,),
    ).fetchone()
    exposure = fresh_broker_exposure(control, datetime.now(UTC))
    positions = {str(item["ticket"]): item for item in exposure["positions"]} if exposure else {}
    orders = {str(item["ticket"]): item for item in exposure["orders"]} if exposure else {}
    trade_ids = tuple(row["id"] for row in rows)
    placeholders = ",".join("?" for _ in trade_ids)
    commands = conn.execute(
        f"""SELECT id, command_type, status, requested_at, completed_at,
                  json_extract(payload_json, '$.trade_order_id') AS trade_order_id
           FROM account_execution_commands WHERE account_label=?
             AND command_type IN ('close_trade_position','partial_trade_position','break_even_trade_position')
             AND json_extract(payload_json, '$.trade_order_id') IN ({placeholders})
           ORDER BY requested_at DESC, id DESC""", (account, *trade_ids),
    ).fetchall()
    by_trade = {}
    for command in commands:
        history = by_trade.setdefault(command["trade_order_id"], [])
        if len(history) < 10 or command["status"] in {"pending", "processing"}:
            history.append({key: command[key] for key in ("id", "command_type", "status", "requested_at", "completed_at")})
    result = []
    for row in rows:
        metadata = json.loads(row["metadata_json"])
        partial = metadata.get("partial_take_profit") or {}
        management = metadata.get("trade_management") or {}
        line_id = metadata.get("line_id") or (metadata.get("candidate_metadata") or {}).get("line_id")
        line = conn.execute(
            """SELECT id,client_group_id,price,status,expires_at,config_json FROM line_reaction_plans
               WHERE id=? AND symbol=? AND account_label=? LIMIT 1""",
            (line_id, symbol, account),
        ).fetchone() if row["playbook"] == "line_reaction_v1" and line_id else None
        linked_line = dict(line) if line else None
        if linked_line:
            linked_line["config"] = json.loads(linked_line.pop("config_json"))
        trade = {key: row[key] for key in (
            "id", "symbol", "account_label", "playbook", "side", "status", "entry_price", "stop_loss",
            "quantity", "created_at", "opened_at", "closed_at", "close_price", "pnl", "pnl_r", "updated_at",
        )}
        if row["status"] == "pending_fill":
            broker_match = orders.get(str(metadata.get("broker_order_id")))
        elif row["status"] == "filled":
            broker_match = positions.get(str(metadata.get("broker_position_id") or metadata.get("broker_order_id")))
        else:
            broker_match = None
        broker_record = None
        if broker_match:
            broker_record = {**broker_match, "as_of_utc": exposure["as_of_utc"],
                             "status": "pending" if row["status"] == "pending_fill" else "open"}
        trade.update(
            state_source="persisted_worker_record", ticket=metadata.get("broker_position_id") or metadata.get("broker_order_id"),
            placed_at=metadata.get("placed_at"), broker_record=broker_record,
            broker_snapshot_at=exposure["as_of_utc"] if exposure else None,
            initial_stop_loss=metadata.get("initial_stop_loss"), initial_quantity=metadata.get("initial_quantity"),
            remaining_volume_estimate=partial.get("remaining_volume_estimate"), take_profit=json.loads(row["take_profit_json"]),
            stop_management_state=metadata.get("stop_management_state"), partial=partial, line=linked_line,
            confirmed_action_history=(management.get("history") or [])[-5:], commands=by_trade.get(row["id"], []),
        )
        result.append(trade)
    return result


def register_line_agent_routes(app, database: Path, symbol: str, account: str, token: str, *, allow_drafts: bool,
                               demo_identity: tuple[int, str] | None = None):
    database = database.resolve()
    expected = f"Bearer {token}".encode()

    def require_agent(authorization: Annotated[str | None, Header()] = None):
        if not compare_digest((authorization or "").encode(), expected):
            raise HTTPException(401, "Invalid Line Reaction agent credentials", headers={"WWW-Authenticate": "Bearer"})

    router = APIRouter(prefix="/api/line-reaction-agent", dependencies=[Depends(require_agent)])

    @router.get("/context")
    def get_line_reaction_context(include_runner_data: bool = False) -> LineReactionContext:
        """Read market context and its freshness. Skip scheduled analysis when analysis_ready is false."""
        now = datetime.now(UTC)
        as_of = now.isoformat()
        with read_snapshot(database) as conn:
            candles = closed_candles(conn, symbol, "M15", as_of, 16)
            candle = candles[-1] if candles else None
            h1 = closed_candles(conn, symbol, "H1", candle["close_time"] if candle else as_of, 16)
            quote = conn.execute(
                """SELECT bid, ask, spread, snapshot_at FROM spread_snapshots
                   WHERE symbol=? AND account_label=? ORDER BY snapshot_at DESC, id DESC LIMIT 1""",
                (symbol, account),
            ).fetchone()
            balance = conn.execute(
                "SELECT balance, equity, currency, snapshot_at FROM account_snapshots WHERE account_label=?",
                (account,),
            ).fetchone()
            worker = conn.execute(
                """SELECT worker_status, heartbeat_at, effective_enabled, open_bot_positions, pending_bot_orders
                   FROM account_execution_controls WHERE account_label=?""", (account,),
            ).fetchone()
            lines = active_lines(conn, symbol, account, as_of)
            management = trade_records(conn, symbol, account) if include_runner_data else None
            recent_history = None
            if include_runner_data:
                recent_history = [dict(row) for row in conn.execute(
                    """SELECT id, direction, price, status, updated_at, expires_at
                       FROM line_reaction_plans WHERE symbol=? AND account_label=?
                         AND status IN ('cancelled','expired') AND updated_at>=?
                       ORDER BY updated_at DESC, id LIMIT 24""",
                    (symbol, account, (now - timedelta(hours=24)).isoformat()),
                )]
            history = ema = structure = profiles = None
            if include_runner_data and candle:
                cutoff = candle["close_time"]
                history, ema, structure = market_features(conn, symbol, cutoff, closed_candles)
                profiles = session_profiles(conn, symbol, cutoff)
        freshness = LineReactionFreshness(
            closed_m15=snapshot_freshness(candle["close_time"] if candle else None, now, 15 * 60),
            quote=snapshot_freshness(quote["snapshot_at"] if quote else None, now, 60),
            heartbeat=snapshot_freshness(worker["heartbeat_at"] if worker else None, now, 60),
        )
        worker_snapshot = dict(worker) if worker else None
        worker_online = bool(worker and worker["worker_status"] == "online" and freshness.heartbeat.status == "fresh")
        if worker_snapshot and worker_snapshot["worker_status"] == "online" and not worker_online:
            worker_snapshot["reported_worker_status"] = worker_snapshot["worker_status"]
            worker_snapshot["worker_status"] = "stale"
        atr = {"M15": atr_data(candles), "H1": atr_data(h1)}
        blockers = [name for name, item in (("closed_m15", freshness.closed_m15), ("quote", freshness.quote),
                                             ("heartbeat", freshness.heartbeat)) if item.status != "fresh"]
        if not worker_online:
            blockers.append("worker_not_online")
        for tf, item in atr.items():
            value = item["value"]
            if value is None or not isfinite(value) or value <= 0:
                blockers.append(f"atr_{tf.lower()}_unavailable")
        return LineReactionContext(
            as_of_utc=as_of,
            symbol=symbol,
            account_label=account,
            closed_m15=candle,
            signal_session=session_name(candle["open_time"]) if candle else None,
            atr_14=atr,
            quote_snapshot=dict(quote) if quote else None,
            account_snapshot=dict(balance) if balance else None,
            worker_snapshot=worker_snapshot,
            freshness=freshness,
            analysis_ready=not blockers, analysis_blockers=blockers, management=management, candles=history,
            ema=ema, swing_zigzag=structure, volume_profile=profiles,
            recent_line_history=recent_history,
            lines=lines[:20],
            lines_truncated=len(lines) > 20,
        )

    @router.get("/candles")
    def get_closed_candles(
        timeframe: Literal["M15", "H1"],
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
        as_of_utc: str | None = None,
    ) -> ClosedCandleResponse:
        """Read up to 100 closed bars, optionally pinned to a timezone-aware timestamp."""
        now = datetime.now(UTC)
        try:
            cutoff = datetime.fromisoformat(as_of_utc) if as_of_utc is not None else now
        except ValueError as exc:
            raise HTTPException(422, "Invalid as_of_utc timestamp") from exc
        if cutoff.tzinfo is None or cutoff > now:
            raise HTTPException(422, "as_of_utc must include a timezone and cannot be in the future")
        as_of = cutoff.astimezone(UTC).isoformat()
        with read_snapshot(database) as conn:
            candles = closed_candles(conn, symbol, timeframe, as_of, limit)
        return ClosedCandleResponse(symbol=symbol, timeframe=timeframe, as_of_utc=as_of, candles=candles)

    @router.get("/lines/{line_id}")
    def get_line_details(line_id: Annotated[str, ApiPath(min_length=1, max_length=100)]) -> LineDetails:
        """Read one Line by ID or group ID within the configured symbol and account."""
        with read_snapshot(database) as conn:
            line = conn.execute(
                """SELECT * FROM line_reaction_plans WHERE symbol=? AND account_label=? AND removed_at IS NULL
                   AND (id=? OR client_group_id=?) ORDER BY (id=?) DESC, id LIMIT 1""",
                (symbol, account, line_id, line_id, line_id),
            ).fetchone()
        if line is None:
            raise HTTPException(404, "Line not found for the configured symbol and account")
        details = row_api(line)
        details["id"] = details["client_group_id"] or details["id"]
        return LineDetails.model_validate(details)

    @router.get("/trades/{trade_id}")
    def get_trade_details(trade_id: Annotated[str, ApiPath(min_length=1, max_length=100)]) -> dict:
        """Read a persisted live trade by internal ID or MT5 ticket."""
        with read_snapshot(database) as conn:
            records = trade_records(conn, symbol, account, trade_id)
        if not records:
            raise HTTPException(404, "Trade not found for the configured symbol and account")
        exact_match = next((record for record in records if record["id"] == trade_id), None)
        if exact_match:
            return exact_match
        if len(records) > 1:
            raise HTTPException(409, "Multiple records share this ticket. Use the trade ID.")
        return records[0]

    def create_scoped_line(draft: LineDraftRequest, *, demo: bool = False) -> LineDetails:
        now = datetime.now(UTC)
        expiry = now + timedelta(minutes=draft.expires_in_minutes)
        with read_snapshot(database) as snapshot:
            recent = closed_candles(snapshot, symbol, "M15", now.isoformat(), 1)
        visual_start = now
        if recent:
            anchor = datetime.fromisoformat(recent[-1]["open_time"])
            if expiry - timedelta(days=7) <= anchor <= now:
                visual_start = anchor
        scope = "demo-arm" if demo else "v2"
        scope_key = sha256(f"{symbol}\0{account}\0{draft.request_id}".encode()).hexdigest()
        body = LineCreate(
            symbol=symbol, account_labels=[account], direction=draft.direction, price=draft.price,
            expires_in_minutes=draft.expires_in_minutes, client_request_id=f"mcp:{scope}:{scope_key}",
            visual_start=visual_start.isoformat(), visual_end=expiry.isoformat(),
            config=draft.config if draft.config is not None else LineConfig(recovery_mode="session_price"),
        )
        def verify_demo(conn):
            actual = conn.execute(
                "SELECT login,server,currency,snapshot_at FROM account_snapshots WHERE account_label=?", (account,),
            ).fetchone()
            worker = conn.execute(
                "SELECT * FROM account_execution_controls WHERE account_label=?", (account,),
            ).fetchone()
            quote = conn.execute(
                "SELECT MAX(snapshot_at) FROM spread_snapshots WHERE symbol=? AND account_label=?", (symbol, account),
            ).fetchone()[0]
            last = closed_candles(conn, symbol, "M15", now.isoformat(), 1)
            if (not actual or (actual["login"], actual["server"]) != demo_identity or actual["currency"] != "USD"
                    or snapshot_freshness(actual["snapshot_at"], now, 60).status != "fresh"):
                raise HTTPException(409, "The configured USD demo account has no fresh worker snapshot")
            if (not worker or not worker["effective_enabled"] or worker["worker_status"] != "online"
                    or (worker["open_bot_positions"], worker["pending_bot_orders"]) != (0, 0)
                    or snapshot_freshness(worker["heartbeat_at"], now, 60).status != "fresh"
                    or snapshot_freshness(quote, now, 60).status != "fresh"):
                raise HTTPException(409, "A fresh, enabled demo worker with no bot exposure is required")
            exposure = fresh_broker_exposure(worker, now)
            if not exposure or exposure["orders"] or exposure["positions"]:
                raise HTTPException(409, "Fresh ticket-level verification of empty demo exposure is required")
            if (not last or last[0]["close_time"] != draft.candle_close_utc
                    or snapshot_freshness(last[0]["close_time"], now, 900).status != "fresh"):
                raise HTTPException(409, "The proposal candle is no longer the current closed M15")
            if conn.execute(
                """SELECT 1 FROM line_reaction_plans WHERE symbol=? AND account_label=? AND direction=? AND price=?
                   AND removed_at IS NULL AND status IN ('draft','armed') AND expires_at>? LIMIT 1""",
                (symbol, account, draft.direction, draft.price, now.isoformat()),
            ).fetchone():
                raise HTTPException(409, "An active Line already covers this price and direction")

        with closing(sqlite3.connect(database.as_uri() + "?mode=rw", uri=True, timeout=2.0)) as conn:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON")
            result = persist_line_draft(
                conn, body, now, verify_replay=True, legacy_request_id=None if demo else f"mcp:{draft.request_id}",
                legacy_default_config=LineConfig() if draft.config is None else None,
                arm_demo_guard=verify_demo if demo else None,
            )
        return LineDetails.model_validate(result)

    @router.post("/lines/drafts")
    def create_line_draft(draft: LineDraftRequest) -> LineDetails:
        if not allow_drafts:
            raise HTTPException(403, "Draft creation is disabled for the Line Reaction agent")
        return create_scoped_line(draft)

    @router.post("/lines/demo-arm")
    def create_armed_demo_line(draft: DemoLineArmRequest) -> LineDetails:
        if demo_identity is None:
            raise HTTPException(403, "Automatic Line arming is disabled")
        return create_scoped_line(draft, demo=True)

    app.include_router(router)
