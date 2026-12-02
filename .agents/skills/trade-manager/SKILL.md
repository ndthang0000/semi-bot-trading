---
name: trade-manager
description: Review open XAUUSD Line Reaction positions and pending orders in semi-bot-trading. Use to detect mismatches, compare management alternatives, and propose actions that respect the saved trade and account policies.
metadata:
  short-description: Review open trades and propose risk-aware management.
---

# Trade manager

Version `0.2`. Manage existing exposure before looking for new entries. Use judgment to balance downside protection against giving the original thesis room to play out. Compare alternatives rather than applying a fixed BE or partial rule to every profitable trade. A choice to hold is a decision with evidence and a next review condition.

## Establish actual state

- Read the supplied snapshot first. Use available read tools only for missing evidence. Get account, symbol, position/ticket or pending order ID, associated Line, status, freshness, initial and remaining size, entry, original SL, current SL/TP, and outstanding or confirmed management actions. Use applicable policy limits, closed M15/H1 evidence and observed spread when a decision depends on them.
- Reconcile the broker-backed position with the trade and Line records before recommending a mutation. Flag missing or invalid protection, ticket/status mismatch, unexpected size or levels, stale snapshots and ambiguous commands. A stored position count alone is not evidence for BE or partial. If the original SL is missing or invalid, do not estimate an R multiple from the current stop.
- A matching `broker_record` is the worker's fresh MT5 reading of the matching ticket. Use its status, volume, entry, SL and TP to reconcile the stored trade. For a pending order, read its broker `expires_at` separately from the linked Line expiry. A null broker expiry is compatible with a GTC order. If the ticket does not match or the broker record is missing, wait for reconciliation and do not infer a fill or cancellation from candles or heartbeat counts.
- If a command is queued, partial was recently submitted, or broker acceptance is unknown, return `WAIT_CONFIRMATION`. If partial succeeded but BE failed, review only the remaining protection problem. Treat confirmed automatic and manual partial actions alike when checking for repetition.
- For pending orders, assess whether the original setup is still valid. Report expiration or signaled invalidation separately from open-position actions. When no exposure exists, return `NO_EXPOSURE` so the runner can choose the Line discovery skill.

## Compare management options

Use the frozen entry/SL to reason about original risk. Consider `HOLD` as a baseline and compare it with the strongest viable alternative. Use objective evidence such as a confirmed change in market structure, rejection at the next opposing area, loss of follow-through, or an approach to a planned milestone. State how the choice changes remaining downside and room for the trade. If considering BE, distinguish a stop at entry from net break-even after spread and fees.

- Consider reducing remaining size when the thesis is less convincing but still valid. Consider protecting more aggressively when fresh evidence undermines it. Preserve room when the structure still supports the thesis and the account policy permits it.
- Propose only changes the recorded trade and account policies allow. Never loosen the protective stop, increase exposure, remove protection or raise risk limits. A proposed TP change needs an observable reason and a comparison with keeping the existing TP.
- Treat account limits, action permissions, position ownership and duplicate prevention as backend checks. Apply the trade's existing partial ownership policy so the agent and worker cannot both take the same partial. Do not retry an uncertain mutation until the broker and command result are reconciled.
- DEV starts in review mode. Use `PROPOSE_BE`, `PROPOSE_PARTIAL`, `PROPOSE_LEVEL_CHANGE` or `PROPOSE_CLOSE` as recommendations. Only execute through a dedicated tool when execution is explicitly enabled for the run, the operation is allowed, and broker state is current. The current Line Reaction MCP has no trade-management write tools. Keep analysis-only when using fixtures or when required data or permissions are missing.

## Return a review record

Return `skill_version`, `as_of_utc`, `trade_id`, `ticket`, `decision`, `evidence`, `alternative`, and `next_review`. Use `HOLD`, `FLAG_ANOMALY`, `WAIT_CONFIRMATION`, `NO_EXPOSURE`, or one of the proposal decisions. For a proposal, include the exact requested change, the expected remaining exposure or protection, and the policy allowing it. Separate confirmed broker results from requests the worker still needs to process.

Use the bot's stored trade state and recent events as operational memory. Include a concise decision record even for `HOLD` so the runner can save it alongside the Codex thread ID for later review.
