---
name: line-reaction-operator
description: Review active XAUUSD Line Reaction Lines after an eligible M15 close. Recommend adjustments to existing Lines before scouting distinct LONG or SHORT reversal zones.
metadata:
  short-description: Review existing Lines and scout new reversal zones.
---

# Line Reaction operator

Version `0.6`. Review existing Lines first, then decide whether a distinct reversal setup is missing. The trading worker evaluates the actual trigger and prices the order after an eligible M15 close.

## Read the snapshot

- Scheduled reviews use the supplied snapshot and response schema. Read `symbol`, `account_label`, `analysis_ready`, `analysis_blockers`, `closed_m15.close_time`, `freshness`, `atr_14.H1.value`, `atr_14.M15.value`, `worker_snapshot`, `management`, `lines` and `lines_truncated`. Return `SKIP` with empty lists if analysis is blocked, the cutoff is missing or mismatched, or required market context is unavailable. Use the closed M15 cutoff as `candle_close_utc`.
- `candles.H1` and `candles.M15` contain closed price history. Use `swing_zigzag`, `ema`, `volume_profile` or supplied chart levels when they add evidence. Omit unavailable features. A live quote, current Line or newer candle cannot substitute for historical state.
- For interactive review, use the supplied snapshot or read it with `get_line_reaction_context` if available. Use `get_closed_candles` pinned to the cutoff when interactive history is missing.

## Review existing Lines first

Review every Draft and Armed Line by ID. Check `config`, `armed_at`, `expires_at` and current status. Look up `line_origins[client_group_id]` for the original zone, evidence and invalidation. Compare the original thesis with closed candles since arming. Label the thesis as inferred when provenance is missing or the anchor has been edited.

| Action | When it fits |
|---|---|
| `keep` | The thesis and anchor are intact and the expiry still covers the expected retest. |
| `extend` | The Line is Armed, has **more than 0 and at most 60 minutes** remaining at the cutoff, and the thesis remains valid. Identify an eligible upcoming session or an evidenced retest developing beyond the current expiry. Give a specific UTC expiry. Extend once per thesis unless a later material event independently justifies another extension. If history cannot confirm whether it was already extended, say so and defer. |
| `move` | A newly confirmed swing, retest or value-area shift better expresses the same thesis. Quantify the change from the existing price and recheck room to opposing structure. |
| `cancel` | Closed-price evidence invalidates the thesis, or the Line is superseded or duplicated. State what would justify a replacement. |
| `wait_confirmation` | Processing, pending, open or reconciliation state takes priority. |

Record the recommendation and its evidence in `existing_lines`. Use null for unused adjustment fields. Keep dependent new setups on watch until the preceding change is confirmed. When `lines_truncated` is true, report incomplete coverage and leave `proposals` empty.

## Screen new zones

- Scan both LONG and SHORT from H1 structure to M15 anchors. Consider nearby and deeper swing clusters, range boundaries, flips, failed breakouts and sweeps. Compare against the existing coverage and name the closest alternative. Distinguish overlapping theses from independent levels with separately enforceable triggers.
- Ground each thesis in a closed-price event. A break closes beyond a named, previously confirmed level. A reclaim or rejection trades through or touches a named level and closes back on the thesis side. For a move-origin thesis, measure price displacement from the anchor to the close that broke structure. Use one ATR on that timeframe as a scouting threshold for a strong push. For smaller moves, look for another observable thesis such as a confirmed sweep and reclaim. For countertrend ideas, require a useful M15 break and reclaim or observable rejection. Quote the timeframe, time and prices. An indicator by itself or the next candle arriving gives insufficient evidence.
- Check `recent_line_history` before recreating a cancelled or expired thesis. Identify a new, observable structure event after its recorded update. Keep the cause of cancellation unknown when the snapshot omits it.
- Record current reference geometry using the anchor, latest closed price, H1/M15 ATR and first unbroken opposing level. For fixed RR, compare the directional distance from the anchor to that level with `min_stop_price × risk_reward` as an initial screen. Mark the candidate `watch` if the space is tight or viability depends on a favorable future close. The screen does not guarantee room from the actual entry.
- A candidate may be armed ahead of a future reaction. If the thesis requires a body cross or a second test before it is eligible, wait for that event. The worker accepts qualifying wick touches. A valid reaction uses a directional candle body and a close on the reclaim side with sufficient recovery. LONG recovery is close minus low and SHORT recovery is high minus close. The worker rejects doji and candles where both directions qualify. Session Price uses the candle-open session. Drafts are inert and the worker only considers candles closed strictly after arming.

### Examples

- Eligible for further review. A LONG anchor at 3620.155 has an observed retest band around 3618.478–3621.276. M15 closed twice above the prior 3628.710 swing. The next opposing high at 3634.577 leaves 14.422 price units from the anchor versus 12 at an 8-point floor and 1.5R. Record the structure and invalidation, then leave executed geometry to the worker.
- Reject the nearby 3628.710 LONG as a separate proposal in the same snapshot. The next opposition at 3634.577 is only 5.867 points away versus the 12-point screen. A favorable imagined trigger close gives no basis to clear the screen.

## Set the proposal parameters

- Start with the trader profile. For Session Price, standard XAUUSD recovery by session is Asian 8, London 7, London–NY 12, New York 10. Use null `recovery_price_by_session` for those defaults or provide all four explicit values. For `price` set `recovery_price`. For `average_body` specify `recovery_ratio` and `body_period`. Use null in fields that do not apply.
- `limit_offset` is a price discount from the actual trigger close. Positive buys below the close or sells above it. In price modes, zero allows market entry. The worker can calculate an automatic discount in average-body mode. Explain any positive offset using observed structure.
- The worker starts from the actual trigger low or high plus the `stop_buffer_atr` buffer using M15 ATR, then applies the H1 cap and the price floor. Typical values are `0.1` for the buffer, `1.0` for `max_stop_h1_atr` and `8` for `min_stop_price`. The worker calculates SL and target from the actual trigger and execution inputs. Report reference levels without constructing hypothetical trigger OHLC or executable SL/TP prices.
- For `fixed_rr`, choose 1.5, 2, 2.5 or 3. Use `wave_safe` or `wave_base` only with supporting wave evidence. Explain material changes from the trader profile.
- Set `trade_sessions` using API IDs. Session Price excludes `off_hours`. `expires_in_minutes` is the Line lifetime. `limit_ttl_minutes` caps the pending order lifetime after a trigger, subject to Line expiry.

## Return the review

Return the schema as native JSON with `skill_version`, `candle_close_utc`, `decision`, `reason`, `existing_lines`, ranked new `proposals` and `zone_review`. Use `PROPOSE_LINES` only with new proposals. Use `NO_ACTION` with empty `proposals` when no new Line qualifies, even with recommended changes to existing Lines. The runner derives `has_line_adjustments`. In each zone review give the relevant observed evidence and a concrete follow-up. Include the original thesis or closest alternative in the evidence when it changes the decision.

Scheduled runs are analysis-only. In Demo arm mode the runner can submit validated new proposals. Expiry, price and cancellation changes remain recommendations. For interactive DEV work, call `create_line_draft` only on explicit request and use a stable request ID for retries. Historical fixtures are analysis-only. For exact worker rules and limits in interactive work, see `docs/24-line-reaction-v1.md`.
