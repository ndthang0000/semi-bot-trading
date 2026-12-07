import json

from .line_reaction import dt


LINE_STATES = {
    "armed": "armed",
    "manual_draft": "draft",
    "triggered": "triggered",
    "signal_reset_session": "armed",
    "filled": "open",
    "closed": "closed",
    "line_expired": "expired",
    "signal_expired": "expired",
    "send_expired": "expired",
    "pending_expired": "expired",
    "pending_cancelled": "cancelled",
    "send_rejected": "rejected",
    "line_invalidated_breakout": "invalidated",
    "manual_move": "armed",
    "manual_extend": "armed",
    "manual_cancelled": "cancelled",
}
TERMINAL_STATES = frozenset({"closed", "expired", "cancelled", "rejected", "invalidated"})


def save_backtest_line_events(conn, run_id, events):
    if conn.execute("SELECT 1 FROM backtest_line_events WHERE run_id=? LIMIT 1", (run_id,)).fetchone():
        return
    conn.executemany(
        """INSERT INTO backtest_line_events (run_id, sequence, event_at, payload_json)
           VALUES (?, ?, ?, ?)""",
        [(run_id, i, event["at"], json.dumps(event, separators=(",", ":"))) for i, event in enumerate(events)],
    )


def list_backtest_line_runs(conn, symbol):
    return [dict(row) for row in conn.execute(
        """SELECT id, created_at, trade_count,
                  json_extract(metadata_json,'$.diagnostics.start_utc') AS start,
                  json_extract(metadata_json,'$.diagnostics.end_utc') AS end,
                  json_extract(metadata_json,'$.diagnostics.swing_offset') AS swing_offset,
                  json_extract(metadata_json,'$.diagnostics.line_source') AS line_source
           FROM backtest_runs
           WHERE symbol=? AND engine='line-reaction'
           AND (json_extract(metadata_json,'$.diagnostics.line_source') = 'manual-replay'
                OR EXISTS (SELECT 1 FROM backtest_line_events WHERE run_id=backtest_runs.id))
           ORDER BY created_at DESC, rowid DESC""", (symbol,),
    )]


def replay_backtest_lines(conn, run_id, symbol, start, cutoff, trades):
    """Project only events that happened by the close of the displayed candle."""
    if not conn.execute(
        "SELECT 1 FROM backtest_runs WHERE id=? AND symbol=? AND engine='line-reaction'", (run_id, symbol),
    ).fetchone():
        raise ValueError("Line Reaction backtest run not found for this symbol")
    events = (json.loads(row[0]) for row in conn.execute(
        """SELECT payload_json FROM backtest_line_events
           WHERE run_id=? AND event_at<=? ORDER BY sequence""", (run_id, dt(cutoff).isoformat()),
    ))
    return project_backtest_lines(events, start, cutoff, trades)


def project_backtest_lines(events, start, cutoff, trades):
    cutoff_at = dt(cutoff)
    start_at = dt(start)
    lines = {}
    order_types = {}
    for event in events:
        kind = event["event"]
        line_id = event["line_id"]
        phase = event.get("phase")
        # Older traces did not distinguish the phases at a candle boundary.
        if kind == "sent":
            order_types[line_id] = event["order_type"]
        if phase is None and (
            kind in {"sent", "send_expired", "send_rejected", "pending_cancelled"}
            or (kind == "filled" and order_types.get(line_id) == "market")
            or (kind == "closed" and event.get("reason") in {"overnight_flatten", "weekend_flatten"})
        ):
            phase = "open"
        if phase == "open" and dt(event["at"]) == cutoff_at:
            continue
        if kind in {"armed", "manual_draft"}:
            previous = lines.get(line_id, {})
            lines[line_id] = {
                **previous,
                "id": line_id, "direction": event["direction"], "price": event["line_price"],
                "armed_at": event["at"], "pivot_at": event.get("pivot_at"), "expires_at": event["expires_at"],
                "state": "armed", "last_event_at": event["at"], "ended_at": None, "events": previous.get("events", []),
                "fibonacci": event.get("fibonacci"),
            }
            lines[line_id].update({key: event[key] for key in ("visual_start", "visual_end", "config") if key in event})
        if kind == "sent":
            state = "pending" if event["order_type"] == "limit" else "triggered"
        elif kind == "manual_save":
            state = lines[line_id]["state"]
            lines[line_id].update(price=event["line_price"], **{
                key: event[key] for key in ("visual_start", "visual_end", "config", "expires_at")
            })
        else:
            state = LINE_STATES.get(kind)
        if state is None or line_id not in lines:
            continue
        line = lines[line_id]
        if kind in {"manual_move", "manual_extend"}:
            line.update(price=event["line_price"], expires_at=event["expires_at"])
        if kind == "manual_move":
            line["visible_from"] = event["at"]
        line["state"] = state
        line["last_event_at"] = event["at"]
        if state in TERMINAL_STATES:
            line["ended_at"] = event["at"]
        line["events"].append(event)

    trade_ids = {trade["metadata"].get("line_id"): trade["id"] for trade in trades}
    return [{**line, "trade_id": trade_ids.get(line["id"])} for line in lines.values()
            if line["ended_at"] is None or dt(line["ended_at"]) >= start_at]


def censor_future_trades(trades, cutoff):
    cutoff_at = dt(cutoff)
    visible = []
    for trade in trades:
        metadata = trade["metadata"]
        entry_phase = metadata.get("entry_phase") or ("open" if trade.get("order_type") == "market" else None)
        if trade.get("opened_at") and dt(trade["opened_at"]) == cutoff_at and entry_phase == "open":
            continue
        exit_phase = metadata.get("exit_phase") or (
            "open" if trade["status"] in {"overnight_flatten", "weekend_flatten"} else None
        )
        closed_at = dt(trade["closed_at"]) if trade["closed_at"] else None
        if closed_at and (closed_at > cutoff_at or (closed_at == cutoff_at and exit_phase == "open")):
            trade.update(status="filled", closed_at=None, close_price=None, pnl=None, pnl_r=None, review=None)
            metadata.pop("pnl", None)
        visible.append(trade)
    return visible
