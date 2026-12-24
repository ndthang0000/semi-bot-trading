"""Advance account-scoped M15 Recovery profiles and durable order attempts."""

from datetime import timedelta
import json
import uuid

from .db import account_is_retired
from .line_reaction import dt
from .line_reaction_worker import line_broker_tick_size
from .m15_recovery import (
    PLAYBOOK, SIGNAL_TTL, RecoveryProfile, execution_is_current, inspect_recovery, stopped_cases,
    load_recovery_inputs, price_recovery, RecoveryPricingError, limit_deadline, persist_recovery_limit,
)


def _record(conn, attempt, status, detail=None, levels=None):
    conn.execute(
        "UPDATE m15_recovery_attempts SET status=?,detail=?,levels_json=COALESCE(?,levels_json) WHERE id=?",
        (status, detail, json.dumps(levels) if levels is not None else None, attempt["id"]),
    )
    conn.commit()


def _active_attempt(conn, account, symbol):
    return conn.execute(
        """SELECT * FROM m15_recovery_attempts WHERE account_label=? AND symbol=?
           AND status IN ('executing','pending','open','reconciliation_required')""", (account, symbol),
    ).fetchone()


def _orders(conn, idea_id):
    order = conn.execute(
        "SELECT status,id,metadata_json FROM trade_orders WHERE trade_idea_id=? ORDER BY created_at DESC LIMIT 1", (idea_id,),
    ).fetchone()
    request = conn.execute(
        """SELECT id,status,created_at,failure_reason FROM execution_requests
           WHERE trade_idea_id=? ORDER BY created_at DESC LIMIT 1""", (idea_id,),
    ).fetchone()
    return order, request


def _reconcile(conn, attempt, profile, order, request, client, broker_symbol, now, env, grace_minutes):
    if order:
        if order["status"] != "pending_fill":
            status = "open" if order["status"] == "filled" else order["status"]
            if status in ("open", "closed", "cancelled", "expired", "stopped", "target_hit", "failed"):
                _record(conn, attempt, status)
            else:
                _record(conn, attempt, "reconciliation_required", f"Trạng thái lệnh chưa rõ: {status}")
            return True
        running = profile and profile["armed_at"] == attempt["armed_at"]
        expiry = limit_deadline(attempt)
        should_cancel = not running or now >= expiry
        if not env.execution_enabled:
            return True
        ticket = str(json.loads(order["metadata_json"] or "{}").get("broker_order_id") or "")
        try:
            state = client.get_pending_order_state(broker_symbol, order_ticket=ticket) if ticket else None
            if state == "pending" and should_cancel:
                client.cancel_pending_order(broker_symbol, order_ticket=ticket, comment="M15 Recovery stop/TTL")
                state = client.get_pending_order_state(broker_symbol, order_ticket=ticket)
        except Exception as exc:
            _record(conn, attempt, "pending", str(exc))
            return True
        if state in ("cancelled", "expired"):
            conn.execute(
                "UPDATE trade_orders SET status=?,closed_at=?,updated_at=? WHERE id=? AND status='pending_fill'",
                (state, now.isoformat(), now.isoformat(), order["id"]),
            )
            _record(conn, attempt, state)
        else:
            detail = "Đang chờ MT5 xác nhận hủy hoặc khớp Limit" if should_cancel else None
            _record(conn, attempt, "pending", detail)
        return True
    if not request:
        return False
    status = request["status"]
    if status in ("pending", "reconciliation_required"):
        if now >= dt(request["created_at"]) + timedelta(minutes=grace_minutes):
            try:
                counts = client.bot_order_counts(broker_symbol, magic=env.mt5_magic)
            except Exception as exc:
                _record(conn, attempt, "reconciliation_required", str(exc))
                return True
            if counts == (0, 0):
                reason = "MT5 xác nhận không còn vị thế hoặc lệnh chờ. Tín hiệu đã đóng."
                conn.execute(
                    "UPDATE execution_requests SET status='failed',failure_reason=?,updated_at=? WHERE id=? AND status IN ('pending','reconciliation_required')",
                    (reason, now.isoformat(), request["id"]),
                )
                _record(conn, attempt, "failed", reason)
            else:
                _record(conn, attempt, "reconciliation_required", "Đang đối soát lần gửi lệnh trước với MT5")
    elif status in ("failed", "cancelled"):
        _record(conn, attempt, status, request["failure_reason"])
    else:
        _record(conn, attempt, "reconciliation_required", "Có yêu cầu gửi lệnh chưa đối soát")
    return True


def _submit(conn, config, env, client, symbol, attempt, idea_id):
    from .live_worker import manual_ai_risk_pct, maybe_execute_candidates

    setup = json.loads(attempt["config_json"])
    direction = "long" if attempt["case_key"].endswith("_buy") else "short"
    side = "buy" if direction == "long" else "sell"
    try:
        quote = client.current_price_for_side(symbol, side)
        needs_spread = side == "sell" and setup["signal"]["recovery_side"] == "same"
        spread = client.get_current_spread(symbol) if needs_spread or env.max_spread_price > 0 else 0
        if env.max_spread_price > 0 and spread > env.max_spread_price:
            _record(conn, attempt, "executing", "Spread exceeds MAX_SPREAD_PRICE")
            return
        levels = price_recovery(attempt["id"], setup, quote, spread=spread, tick_size=line_broker_tick_size(client, symbol))
        persist_recovery_limit(conn, {"id": attempt["id"], **levels})
        _record(conn, attempt, "executing", levels={key: levels[key] for key in ("entry", "stop_loss", "take_profit", "expires_at")})
        candidate = {
            "id": attempt["id"], "symbol": config.symbol, "timeframe": "M15", "playbook": PLAYBOOK,
            "direction": direction, "status": "eligible", "score": 1, "related_zone_ids": [],
            "reason": ["Closed M15 single-ended recovery"], **levels,
        }
        risk = env.risk_per_trade_pct if env.account_profile == "ftmo_challenge" and env.risk_per_trade_pct is not None else (
            manual_ai_risk_pct(env.account_profile, env.risk_per_trade_pct)
        )
        maybe_execute_candidates(conn, config, env, client, [candidate], symbol, risk_pct_override=risk)
        order, request = _orders(conn, idea_id)
        if order:
            _record(conn, attempt, "pending" if order["status"] == "pending_fill" else "open",
                    levels={key: candidate[key] for key in ("entry", "stop_loss", "take_profit", "expires_at")})
        elif request and request["status"] in ("failed", "cancelled"):
            _record(conn, attempt, request["status"], request["failure_reason"])
        elif not request:
            gate = conn.execute(
                """SELECT message_payload_json FROM alert_events
                   WHERE account_label=? AND EXISTS (
                     SELECT 1 FROM json_each(entity_ids_json) WHERE value=?
                   ) ORDER BY created_at DESC LIMIT 1""",
                (env.account_label, attempt["id"]),
            ).fetchone()
            reasons = json.loads(gate["message_payload_json"]).get("reason", []) if gate else []
            spread_cap = env.max_spread_price
            detail = " · ".join(reasons) or (
                "Spread vượt giới hạn" if spread_cap > 0 and client.get_current_spread(symbol) > spread_cap
                else "Worker đang chờ điều kiện gửi lệnh"
            )
            _record(conn, attempt, "executing", detail)
    except RecoveryPricingError as exc:
        _record(conn, attempt, "skipped", str(exc))
    except Exception as exc:
        _record(conn, attempt, "executing", str(exc))


def process_m15_recovery(conn, config, env, client, broker_symbol, now):
    from .live_worker import account_execution_is_enabled, live_trade_idea_id

    account, symbol = env.account_label, config.symbol
    profile_row = conn.execute(
        """SELECT p.armed_at,p.expires_at,p.updated_at,
                  COALESCE(s.config_json,p.config_json) AS config_json
           FROM m15_recovery_profiles p LEFT JOIN m15_recovery_settings s ON s.symbol=p.symbol
           WHERE p.account_label=? AND p.symbol=?""", (account, symbol),
    ).fetchone()
    attempt = _active_attempt(conn, account, symbol)
    if attempt:
        idea_id = live_trade_idea_id(attempt["id"], account_label=account)
        order, request = _orders(conn, idea_id)
        if _reconcile(conn, attempt, profile_row, order, request, client, broker_symbol, now, env,
                      config.strategy.line_reaction_v1_pending_intent_grace_minutes):
            return
        if not execution_is_current(conn, attempt["id"], account, symbol, now):
            _record(conn, attempt, "expired", "Hết thời hạn tín hiệu, phiên hoặc Arm")
            return
        if account_execution_is_enabled(conn, env):
            _submit(conn, config, env, client, broker_symbol, attempt, idea_id)
        return
    if (not profile_row or not profile_row["armed_at"] or now >= dt(profile_row["expires_at"])
            or account_is_retired(conn, account)):
        return

    profile = RecoveryProfile.model_validate_json(profile_row["config_json"])
    inputs = load_recovery_inputs(conn, symbol, now)
    decision, setup = inspect_recovery(
        conn, symbol, profile, *inputs, now, profile_row["armed_at"], profile_row["expires_at"],
    )
    if setup and dt(setup["signal"]["signal_close_time"]) <= dt(profile_row["updated_at"]):
        setup = None
        decision["detail"] = "Chờ nến M15 đóng sau khi cập nhật cấu hình"
    enabled = account_execution_is_enabled(conn, env)
    if setup and not enabled:
        decision["detail"] = "Recovery đủ điều kiện · chế độ quan sát, account execution đang tắt"
    conn.execute("BEGIN IMMEDIATE")
    try:
        if setup and setup["case_key"] in stopped_cases(conn, account, symbol, profile_row["armed_at"]):
            setup = None
            decision["detail"] = "Case đã chạm SL · Dừng và Arm lại để giao dịch tiếp"
        still_armed = conn.execute(
            """UPDATE m15_recovery_profiles SET last_decision_json=? WHERE account_label=? AND symbol=?
               AND armed_at=? AND updated_at=? AND NOT EXISTS (
                 SELECT 1 FROM account_execution_controls WHERE account_label=? AND worker_status='retired'
               )""",
            (json.dumps(decision, ensure_ascii=False), account, symbol, profile_row["armed_at"], profile_row["updated_at"], account),
        ).rowcount
        if not (still_armed and setup and enabled):
            conn.commit()
            return
        identifier = "m15rec-" + uuid.uuid4().hex
        inserted = conn.execute(
            """INSERT OR IGNORE INTO m15_recovery_attempts
               (id,account_label,symbol,signal_close,armed_at,expires_at,case_key,config_json,signal_json,status)
               VALUES(?,?,?,?,?,?,?,?,?,'executing')""",
            (identifier, account, symbol, setup["signal"]["signal_close_time"], profile_row["armed_at"],
             setup["expires_at"], setup["case_key"], json.dumps(setup), json.dumps(setup["signal"])),
        ).rowcount
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    if inserted:
        attempt = _active_attempt(conn, account, symbol)
        if attempt and attempt["id"] == identifier:
            _submit(conn, config, env, client, broker_symbol, attempt, live_trade_idea_id(identifier, account_label=account))
