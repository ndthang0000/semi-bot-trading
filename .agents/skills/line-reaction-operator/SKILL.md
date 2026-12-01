---
name: line-reaction-operator
description: Operate the XAUUSD Line Reaction playbook in semi-bot-trading. Use after an M15 close to infer reversal zones from supplied market data, propose multiple LONG and SHORT Lines, and configure DEV Drafts.
metadata:
  short-description: Find reversal zones and configure Line Reaction Drafts.
---

# Line Reaction operator

Version `0.3`. The agent selects price zones and configures Lines in advance. The trading worker watches Armed Lines and determines whether a later M15 candle triggers an order. An M15 close is the time to reassess zones. A new zone can be proposed before price reaches it.

## 1. Read the market state

- Use the supplied snapshot first. Otherwise call `get_line_reaction_context`. For scheduled runs, require `analysis_ready=true`, a closed M15 candle, and a close time that matches the job's UTC close time. Return `SKIP` if these checks fail.
- Use OHLC, market structure, ATR, and any supplied Fibo, Volume Profile or other levels that help explain the setup. If the snapshot contains only the latest M15 candle, call `get_closed_candles` for the missing H1 or M15 history. Pin history to the job close. Quote, Line and account state from the latest snapshot cannot stand in for historical state in replay.
- Derive swing and range levels from supplied closed candles when needed. Include the timeframe, price, and candle time or feature name behind each level. Leave unavailable indicators out of the reasoning.

## 2. Find zones and draw Lines

1. Scan both sides of the current close. Look beyond the nearest swing and consider deeper zones that would matter if the first level fails. On H1 and M15, consider swing clusters, range edges, origins of strong moves, support/resistance flips, failed breakouts, and sweep-and-reclaim setups. These are prompts for exploration. Compare other price-based hypotheses when the supplied data supports them.
2. For each defensible candidate, compare the original reaction, later retests or clean closes through it, and room to the next opposing structure. Distinguish a local M15 retest from an H1 level. Use supplied POC/VAH/VAL or Fibo as additional evidence. A distant zone is worth listing when it represents a different scenario, for example a breakout origin that becomes relevant after nearby support fails.
3. Choose a precise anchor inside each shortlisted zone and explain why that price represents the thesis. Compare it with another plausible anchor when the choice matters, for example the prior flip level versus the actual rejection high. Treat nearby wick extremes and reclaim prices as one zone when they express the same thesis. Separate them only when each has independent evidence and a distinct activation scenario.
4. Classify candidates as `propose`, `watch`, `keep_existing`, or `reject`. Use `watch` when the level is relevant only after a stated condition, `keep_existing` when an equivalent Draft or Armed Line still covers the thesis, and `reject` when the evidence is weak. Rank proposals by evidence, reaction quality, room to opposing structure, and clarity of invalidation. Several distinct LONG and SHORT Lines can coexist. Report matching IDs under `existing_lines` when available; if the list is truncated, flag duplicate checking as incomplete before saving.
5. Return `NO_ACTION` if no zone is good enough to propose. A new Line does not require a reaction on the just-closed candle.

## 3. Configure each Line

Use these exact `LineConfig` fields. Give a short reason for each departure from the trader's profile or the bot defaults.

| Purpose | Configuration and behavior |
|---|---|
| Recovery size | Start with `recovery_mode: session_price`. Default thresholds in XAUUSD price units: Asian 8, London 7, London–NY 12, New York 10. Use `recovery_price_by_session` to adjust a particular session or `recovery_mode: price` with `recovery_price` for a fixed threshold. Use `average_body` with `recovery_ratio` and `body_period` if the thesis explicitly depends on recent candle bodies. |
| Độ trả giá | `limit_offset` is the discount in XAUUSD price units from the trigger close. Positive means buy below the close for LONG or sell above for SHORT. Zero allows market entry in the price modes. The worker can calculate an automatic discount in `average_body` mode. Choose a positive offset only when a retracement level is visible and still leaves the entry on the valid side of the estimated wick stop. |
| SL | `stop_buffer_atr` adds a multiple of M15 ATR beyond the signal low for LONG or signal high for SHORT. The default buffer is `0.1`. `min_stop_price` defaults to `8` price units and `max_stop_h1_atr` to `1.0`. The worker applies the cap before the floor. Use H1/M15 ATR to explain any change, and label any SL price shown before the trigger as an estimate. |
| TP | Use `target_mode: fixed_rr` and one of the supported `risk_reward` values: 1.5, 2, 2.5 or 3. Check that the estimated target has room before opposing structure. Use `wave_safe` or `wave_base` only when the supplied wave evidence supports the worker's rules. |
| Duration | Use `trade_sessions` with the API IDs `asian`, `london`, `london_ny`, `new_york`, or `off_hours`. Session Price excludes `off_hours`. `expires_in_minutes` is a proposal field outside `config`. `limit_ttl_minutes` belongs inside `config` and controls a pending order after a trigger. The worker also caps pending expiry at the Line's expiry. |

Use positive ATR(14) for H1 and M15 when adjusting ATR-based settings. Keep established settings when there is evidence for the zone but insufficient evidence to tune a value. If the planned SL or TP would conflict with the structure and supported settings cannot resolve it, omit that proposal. The worker computes final entry, SL, TP and lot size from the trigger and broker data.

## 4. Interpret a reaction on an existing Line

- The intended body-cross setup is a strong M15 candle opening below and closing above a LONG Line, or opening above and closing below a SHORT Line. Calculate LONG recovery as `close - low` and SHORT recovery as `high - close`. Apply the Line's configured threshold. Reject doji and cases where both directions meet the threshold, including equality. For Session Price, the threshold session is based on the candle open.
- The current worker accepts a wick touch with a directionally valid body and a close on the reclaim side. It does not require the open to be on the other side. Label wick-only reactions separately from body crosses. If strict body crossing must be enforced before order submission, flag it as a worker change required.
- A Draft is inert. For an Armed Line, only a candle closed strictly after `armed_at` can qualify. The worker still checks session, expiry, spread, risk and the account's execution slot. Multiple Lines can wait together without implying multiple simultaneous orders on one account. Use Line details to verify worker state instead of declaring a fill from OHLC.

## 5. Output and DEV writes

Return `candle_close_utc`, `decision` (`SKIP`, `NO_ACTION` or `PROPOSE_LINES`), `reason`, `existing_lines` and a ranked `proposals` array. Each proposal contains `direction` (`long` or `short`), `zone`, `price`, `evidence`, `invalidation`, `expires_in_minutes`, and `config`. In `zone_review`, provide a compact comparison of the meaningful proposed, watch and rejected zones. For each, give the concrete observation with timeframe/time or feature, the interpretation, the chosen anchor or reason to defer, and what would change the assessment. Include the strongest alternative when choosing between close candidates. Keep these fields structured for the runner. Report saved Draft IDs separately.

Call `create_line_draft` only when the user explicitly requests a DEV write and the tool is available. Reuse a stable `request_id` for retries of the same proposal, scoped to its side and price. Historical fixtures are analysis-only. Arming, editing existing Lines and cancelling orders use the dashboard workflow. For detailed worker rules and configuration limits, read `docs/24-line-reaction-v1.md` from the repository root.
