"""Authenticated dashboard controls for account-scoped recovery profiles."""

from contextlib import closing
from datetime import datetime, timedelta, timezone
import json

from fastapi import Depends, HTTPException
from typing import Literal
from pydantic import BaseModel, Field

from .db import connect
from .line_reaction import dt
from .m15_recovery import RecoveryProfile, limit_deadline, stopped_cases
from .trading_sessions import session_catalog_api


def _attempt_view(row, running, now):
    view = dict(row)
    view["levels"] = json.loads(row["levels"] or "null")
    del view["config_json"], view["armed_at"]
    stopped = running.get(row["account_label"]) != row["armed_at"]
    if row["status"] == "pending":
        deadline = limit_deadline(row)
        view["limit_deadline"] = deadline.isoformat()
        if stopped or now >= deadline:
            view["status"] = "cancelling"
    elif stopped and row["status"] in ("executing", "reconciliation_required"):
        view["status"] = "reconciliation_required"
    return view


def _response(conn, symbol, now):
    settings = conn.execute("SELECT * FROM m15_recovery_settings WHERE symbol=?", (symbol,)).fetchone()
    rows = conn.execute(
        "SELECT * FROM m15_recovery_profiles WHERE symbol=? ORDER BY updated_at DESC,account_label", (symbol,),
    ).fetchall()
    active = [r for r in rows if r["armed_at"] and r["expires_at"] and now < dt(r["expires_at"])]
    # Before the first shared save, retain legacy live sessions and use the latest draft as a seed.
    seed = settings or next(iter(active or rows), None)
    profile = RecoveryProfile.model_validate_json(seed["config_json"]) if seed else RecoveryProfile()
    attempts = conn.execute(
        """SELECT id,account_label,case_key,signal_close,expires_at,status,detail,levels_json AS levels,
                  config_json,armed_at FROM m15_recovery_attempts
           WHERE symbol=? AND (status IN ('executing','pending','open','reconciliation_required')
             OR id IN (SELECT id FROM m15_recovery_attempts WHERE symbol=? ORDER BY signal_close DESC LIMIT 30))
           ORDER BY signal_close DESC""", (symbol, symbol),
    ).fetchall()
    running = {r["account_label"]: r["armed_at"] for r in active}
    views = [_attempt_view(a, running, now) for a in attempts]
    # Keep the original pricing plan for audit. Display the reconciled trade instead.
    if views:
        from .live_worker import live_trade_idea_id
        by_idea = {live_trade_idea_id(v["id"], account_label=v["account_label"]): v for v in views}
        for order in conn.execute(
            """SELECT trade_idea_id,account_label,entry_price,order_type,metadata_json FROM trade_orders
               WHERE source='live' AND symbol=? AND status IN ('filled','closed')
               AND trade_idea_id IN (SELECT value FROM json_each(?))""",
            (symbol, json.dumps(list(by_idea))),
        ):
            view = by_idea[order["trade_idea_id"]]
            if not view["levels"] or view["account_label"] != order["account_label"]:
                continue
            metadata = json.loads(order["metadata_json"] or "{}")
            view["levels"]["entry_pending"] = bool(
                metadata.get("broker_entry_pending") or
                (order["order_type"] == "market" and not metadata.get("broker_position_entry_price"))
            )
            view["levels"]["entry"] = metadata.get("broker_position_entry_price") or order["entry_price"]
    return {
        "profile": profile.model_dump(), "armed": bool(active), "legacy": bool(active and not settings),
        "updated_at": seed["updated_at"] if seed else None,
        "selected_accounts": json.loads(settings["selected_accounts_json"]) if settings else [],
        "targets": [{"account": r["account_label"], "expires_at": r["expires_at"],
                     "stopped_cases": stopped_cases(conn, r["account_label"], symbol, r["armed_at"])}
                    for r in active],
        "decisions": [{"account": r["account_label"], "decision": json.loads(r["last_decision_json"])}
                      for r in active if r["last_decision_json"]],
        "attempts": views,
        "sessions": session_catalog_api(),
    }


class Change(BaseModel):
    action: Literal["arm", "save", "apply", "stop"]
    updated_at: str | None
    accounts: list[str] = Field(default_factory=list)
    profile: RecoveryProfile | None = None


def register_recovery_routes(app, config, require_auth):
    route = "/api/m15-recovery"
    symbol = config.symbol

    @app.get(route)
    def get_recovery(_: str = Depends(require_auth)):
        with closing(connect(config.database)) as conn, conn:
            conn.execute("BEGIN")
            return _response(conn, symbol, datetime.now(timezone.utc))

    @app.post(route + "/change")
    def change(body: Change, _: str = Depends(require_auth)):
        action, profile = body.action, body.profile
        if action != "stop":
            if not profile or profile.has_conflict():
                raise HTTPException(422, "Chọn một hướng lệnh cho mỗi Recovery")
            if action != "save" and not any(case.enabled for case in profile.cases.values()):
                raise HTTPException(422, "Chọn ít nhất một case")
        if action == "arm" and (not body.accounts or len(set(body.accounts)) != len(body.accounts)):
            raise HTTPException(422, "Chọn ít nhất một tài khoản và không chọn trùng")
        if action != "arm" and body.accounts:
            raise HTTPException(422, "Chỉ chọn tài khoản khi Arm")
        with closing(connect(config.database)) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            now = datetime.now(timezone.utc)
            stamp = now.isoformat()
            current = _response(conn, symbol, now)
            if current["updated_at"] != body.updated_at or current["armed"] != (action in ("apply", "stop")):
                raise HTTPException(409, "Cấu hình hoặc phiên đã thay đổi. Tải lại trước khi tiếp tục.")
            if action == "apply" and (current["legacy"] or profile.duration_minutes != current["profile"]["duration_minutes"]):
                raise HTTPException(409, "Không thể thay đổi thời hạn hoặc cập nhật phiên cũ")
            if action == "stop":
                profile = RecoveryProfile.model_validate(current["profile"])
            conn.execute(
                """INSERT INTO m15_recovery_settings(symbol,config_json,updated_at) VALUES(?,?,?)
                   ON CONFLICT(symbol) DO UPDATE SET config_json=excluded.config_json,updated_at=excluded.updated_at""",
                (symbol, profile.model_dump_json(), stamp),
            )
            if action in ("arm", "stop"):
                # Capture the running group before Stop clears its execution state.
                selected = body.accounts if action == "arm" else [t["account"] for t in current["targets"]]
                conn.execute("UPDATE m15_recovery_settings SET selected_accounts_json=? WHERE symbol=?",
                             (json.dumps(selected), symbol))
            if action == "arm":
                expiry = (now + timedelta(minutes=profile.duration_minutes)).isoformat()
                for account in body.accounts:
                    if any(a["account_label"] == account and a["status"] in ("cancelling", "reconciliation_required")
                           for a in current["attempts"]):
                        raise HTTPException(409, f"{account} pending MT5 confirmation")
                    control = conn.execute("SELECT worker_status FROM account_execution_controls WHERE account_label=?",
                                           (account,)).fetchone()
                    if not control or control["worker_status"] == "retired":
                        raise HTTPException(409, f"{account} chưa đăng ký worker hoặc đã lưu trữ")
                    # config_json is a legacy NOT NULL column. New rows store execution state only.
                    conn.execute(
                        """INSERT INTO m15_recovery_profiles(account_label,symbol,config_json,updated_at,armed_at,expires_at)
                           VALUES(?,?,'{}',?,?,?) ON CONFLICT(account_label,symbol) DO UPDATE SET
                           updated_at=excluded.updated_at,last_decision_json=NULL,
                           armed_at=excluded.armed_at,expires_at=excluded.expires_at""",
                        (account, symbol, stamp, stamp, expiry),
                    )
            elif action == "apply":
                conn.execute("""UPDATE m15_recovery_profiles SET updated_at=?,last_decision_json=NULL
                                WHERE symbol=? AND armed_at IS NOT NULL""", (stamp, symbol))
            elif action == "stop":
                conn.execute("""UPDATE m15_recovery_profiles SET armed_at=NULL,expires_at=NULL,updated_at=?
                                WHERE symbol=? AND armed_at IS NOT NULL""", (stamp, symbol))
            return _response(conn, symbol, now)
