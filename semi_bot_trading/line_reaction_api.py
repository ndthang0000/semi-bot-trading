from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
import uuid

from fastapi import Depends, HTTPException
from .db import account_is_retired, connect
from .line_reaction import LineConfig, LineCreate, dt
from .trading_sessions import session_catalog_api


def row_api(row):
    result = dict(row)
    result["config"] = LineConfig.model_validate(json.loads(result.pop("config_json"))).model_dump()
    result["signal"] = json.loads(result.pop("signal_json") or "null")
    return result


def _group_rows(rows):
    groups = {}
    for raw in rows:
        row = row_api(raw)
        group_id = row.get("client_group_id") or row["id"]
        groups.setdefault(group_id, []).append(row)
    status_order = ("open", "executing", "pending", "reconciliation_required", "cancel_requested", "armed", "draft", "failed", "expired", "cancelled", "closed")
    priority = {name: index for index, name in enumerate(status_order)}
    plans = []
    for group_id, members in groups.items():
        representative = dict(members[0])
        representative["id"] = group_id
        representative["client_group_id"] = group_id
        representative["member_ids"] = [member["id"] for member in members]
        representative["account_labels"] = sorted(member["account_label"] for member in members)
        representative["status"] = min((member["status"] for member in members), key=lambda value: priority.get(value, 99))
        representative["account_statuses"] = {member["account_label"]: member["status"] for member in members}
        errors = [member["last_error"] for member in members if member.get("last_error")]
        representative["last_error"] = " · ".join(dict.fromkeys(errors)) or None
        plans.append(representative)
    return plans


def _fetch_group(conn, identifier):
    return conn.execute(
        "SELECT * FROM line_reaction_plans WHERE (client_group_id=? OR id=?) AND removed_at IS NULL ORDER BY created_at, id",
        (identifier, identifier),
    ).fetchall()


def _group_api(rows):
    plans = _group_rows(rows)
    return plans[0] if plans else None


def _validate_accounts(conn, labels):
    placeholders = ",".join("?" * len(labels))
    registered = dict(conn.execute(
        f"SELECT account_label,worker_status FROM account_execution_controls WHERE account_label IN ({placeholders})",
        labels,
    ).fetchall())
    missing = [label for label in labels if label not in registered]
    if missing:
        raise HTTPException(422, "Account worker must register before creating a line: " + ", ".join(missing))
    retired = [label for label in labels if registered[label] == "retired"]
    if retired:
        raise HTTPException(409, "Retired account cannot receive Lines: " + ", ".join(retired))


def _expiry(body, now):
    if body.expires_in_minutes is not None:
        expires = now + timedelta(minutes=body.expires_in_minutes)
    elif body.visual_end is not None:
        expires = dt(body.visual_end)
    else:
        expires = now + timedelta(minutes=body.expires_in_minutes or 360)
    if expires <= now:
        raise HTTPException(422, "Line end must be in the future")
    return expires.isoformat()


def create_line_draft(
    conn, body: LineCreate, now: datetime, *, verify_replay: bool = False, legacy_request_id: str | None = None,
    legacy_default_config: LineConfig | None = None,
    arm_demo_guard=None,
):
    """Persist a Draft with the same transaction and lifecycle for API and MCP callers."""
    conn.execute("BEGIN IMMEDIATE")
    if body.client_request_id:
        existing = conn.execute(
            "SELECT client_group_id,id FROM line_reaction_plans WHERE client_request_id=? ORDER BY created_at LIMIT 1",
            (body.client_request_id,),
        ).fetchone()
        replay_config = body.config
        if existing is None and legacy_request_id is not None:
            existing = conn.execute(
                """SELECT client_group_id,id FROM line_reaction_plans
                   WHERE client_request_id=? AND symbol=? AND account_label=? ORDER BY created_at LIMIT 1""",
                (legacy_request_id, body.symbol, body.account_labels[0]),
            ).fetchone()
            if legacy_default_config is not None:
                replay_config = legacy_default_config
        if existing:
            rows = _fetch_group(conn, existing["client_group_id"] or existing["id"])
            conn.rollback()
            if verify_replay and (
                {row["account_label"] for row in rows} != set(body.account_labels)
                or any(
                    row["symbol"] != body.symbol or row["direction"] != body.direction or row["price"] != body.price
                    or LineConfig.model_validate_json(row["config_json"]) != replay_config
                    or (dt(row["expires_at"]) - dt(row["created_at"])) != timedelta(minutes=body.expires_in_minutes or 360)
                    for row in rows
                )
            ):
                raise HTTPException(409, "Request ID already used for a different or removed Line")
            return _group_api(rows)
    _validate_accounts(conn, body.account_labels)
    if arm_demo_guard is not None:
        arm_demo_guard(conn)
    expires_at = _expiry(body, now)
    group_id = str(uuid.uuid4())
    for label in body.account_labels:
        conn.execute("""INSERT INTO line_reaction_plans
            (id,client_group_id,symbol,account_label,direction,price,status,config_json,expires_at,created_at,updated_at,
             visual_start,visual_end,client_request_id,armed_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (str(uuid.uuid4()), group_id, body.symbol, label, body.direction, body.price,
             "armed" if arm_demo_guard is not None else "draft", body.config.model_dump_json(),
             expires_at, now.isoformat(), now.isoformat(), body.visual_start, body.visual_end,
             body.client_request_id, now.isoformat() if arm_demo_guard is not None else None))
    result = _group_api(_fetch_group(conn, group_id))
    conn.commit()
    return result


def register_line_routes(app, config, require_auth):
    @app.get("/api/line-reactions")
    def list_lines(_: str = Depends(require_auth)):
        with closing(connect(config.database)) as conn:
            rows = conn.execute(
                """WITH latest_groups AS (
                    SELECT COALESCE(client_group_id,id) AS group_id,
                           MAX(created_at) AS latest_created_at,
                           MAX(CASE WHEN status NOT IN ('failed','expired','cancelled','closed')
                               THEN 1 ELSE 0 END) AS is_active
                    FROM line_reaction_plans
                    WHERE removed_at IS NULL
                    GROUP BY COALESCE(client_group_id,id)
                    ORDER BY is_active DESC,latest_created_at DESC
                    LIMIT 20
                )
                SELECT plans.*
                FROM latest_groups
                JOIN line_reaction_plans AS plans
                  ON COALESCE(plans.client_group_id,plans.id)=latest_groups.group_id
                WHERE plans.removed_at IS NULL
                ORDER BY latest_groups.is_active DESC,latest_groups.latest_created_at DESC,
                         plans.created_at,plans.id"""
            ).fetchall()
            return {"plans": _group_rows(rows), "sessions": session_catalog_api()}

    @app.post("/api/line-reactions")
    def create_line(body: LineCreate, _: str = Depends(require_auth)):
        if body.symbol != config.symbol:
            raise HTTPException(422, "Unsupported symbol")
        with closing(connect(config.database)) as conn:
            return create_line_draft(conn, body, datetime.now(timezone.utc))

    @app.patch("/api/line-reactions/{identifier}")
    def edit_line(identifier: str, body: LineCreate, _: str = Depends(require_auth)):
        now = datetime.now(timezone.utc)
        with closing(connect(config.database)) as conn:
            conn.execute("BEGIN IMMEDIATE")
            rows = _fetch_group(conn, identifier)
            if not rows:
                raise HTTPException(404, "Line not found")
            statuses = {row["status"] for row in rows}
            if len(statuses) != 1 or not statuses <= {"draft", "armed"}:
                raise HTTPException(409, "Only Draft or Armed lines can be edited")
            if body.symbol != config.symbol:
                raise HTTPException(422, "Unsupported symbol")
            if any(row["direction"] != body.direction for row in rows):
                raise HTTPException(422, "Line direction cannot be changed")
            _validate_accounts(conn, body.account_labels)
            expires_at = _expiry(body, now)
            group_id = rows[0]["client_group_id"] or rows[0]["id"]
            group_status = rows[0]["status"]
            group_armed_at = rows[0]["armed_at"]
            if group_status == "armed" and any(row["price"] != body.price for row in rows):
                group_armed_at = now.isoformat()
            current = {row["account_label"]: row for row in rows}
            wanted = set(body.account_labels)
            for label, row in current.items():
                if label not in wanted:
                    conn.execute(
                        "UPDATE line_reaction_plans SET status='cancelled',removed_at=?,updated_at=? WHERE id=?",
                        (now.isoformat(), now.isoformat(), row["id"]),
                    )
                    continue
                conn.execute("""UPDATE line_reaction_plans SET price=?,config_json=?,expires_at=?,updated_at=?,
                    visual_start=?,visual_end=?,client_group_id=?,armed_at=?,signal_json=NULL WHERE id=?""",
                    (body.price, body.config.model_dump_json(), expires_at, now.isoformat(),
                     body.visual_start, body.visual_end, group_id, group_armed_at, row["id"]))
            for label in wanted - set(current):
                conn.execute("""INSERT INTO line_reaction_plans
                    (id,client_group_id,symbol,account_label,direction,price,status,config_json,armed_at,expires_at,created_at,updated_at,visual_start,visual_end)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (str(uuid.uuid4()), group_id, body.symbol, label, body.direction, body.price,
                     group_status, body.config.model_dump_json(), group_armed_at, expires_at, now.isoformat(), now.isoformat(),
                     body.visual_start, body.visual_end))
            conn.commit()
            return _group_api(_fetch_group(conn, group_id))

    @app.post("/api/line-reactions/{identifier}/{action}")
    def change_line(identifier: str, action: str, _: str = Depends(require_auth)):
        if action not in {"arm", "cancel"}:
            raise HTTPException(422, "Unknown action")
        now = datetime.now(timezone.utc)
        with closing(connect(config.database)) as conn:
            conn.execute("BEGIN IMMEDIATE")
            rows = _fetch_group(conn, identifier)
            if not rows:
                raise HTTPException(404, "Line not found")
            group_id = rows[0]["client_group_id"] or rows[0]["id"]
            if action == "arm":
                if any(account_is_retired(conn, row["account_label"]) for row in rows):
                    raise HTTPException(409, "A retired account cannot arm this Line")
                if any(row["status"] != "draft" or dt(row["expires_at"]) <= now for row in rows):
                    raise HTTPException(409, "Only an unexpired Draft can be armed")
                try:
                    for row in rows:
                        LineConfig.model_validate_json(row["config_json"]).validate_stop_limits()
                except ValueError as exc:
                    raise HTTPException(422, str(exc)) from exc
                conn.execute("""UPDATE line_reaction_plans SET status='armed',armed_at=?,updated_at=?
                    WHERE (client_group_id=? OR id=?) AND removed_at IS NULL""",
                    (now.isoformat(), now.isoformat(), group_id, group_id))
            else:
                cancellable = {"draft", "armed", "executing", "pending", "cancel_requested"}
                if not any(row["status"] in cancellable for row in rows):
                    raise HTTPException(409, "This line cannot be cancelled; filled trades keep their SL/TP")
                for row in rows:
                    if row["status"] not in cancellable:
                        continue
                    next_status = "cancel_requested" if row["status"] in {"executing", "pending", "cancel_requested"} else "cancelled"
                    conn.execute("UPDATE line_reaction_plans SET status=?,updated_at=? WHERE id=?",
                                 (next_status, now.isoformat(), row["id"]))
            conn.commit()
            return _group_api(_fetch_group(conn, group_id))
