---
name: line-reaction-operator
description: Review active XAUUSD Line Reaction Lines after each M15 close. Propose justified adjustments to existing Lines before scouting new LONG or SHORT reversal zones.
metadata:
  short-description: Review existing Lines and scout new reversal zones.
---

# Line Reaction operator

Version `0.5`. The trading worker watches Armed Lines and determines whether a later M15 candle triggers an order. At each scheduled review, decide which existing Lines still cover the market before looking for a distinct setup that is missing.

## 1. Read the market state

- Use the supplied snapshot first. Otherwise call `get_line_reaction_context`. For scheduled runs, require `analysis_ready=true`, a closed M15 candle, and a close time that matches the job's UTC close time. Return `SKIP` if these checks fail.
- Use OHLC, market structure, ATR, and any supplied Fibo, Volume Profile or other levels that help explain the setup. If the snapshot contains only the latest M15 candle, call `get_closed_candles` for the missing H1 or M15 history. Pin history to the job close. Quote, Line and account state from the latest snapshot cannot stand in for historical state in replay.
- Derive swing and range levels from supplied closed candles when needed. Include the timeframe, price, and candle time or feature name behind each level. Leave unavailable indicators out of the reasoning.

## 2. Review existing Lines

Review every supplied Draft and Armed Line by ID before scouting. Look up its `client_group_id` in `line_origins` for the original evidence, zone and invalidation. Compare them with what actually happened since arming. If the origin is missing, or the current anchor was edited, label any inferred thesis and avoid treating it as the trader's original intent. Check the remaining time, eligible sessions and worker state.

| Decision | Evidence needed |
|---|---|
| `keep` | The anchor still expresses the thesis and the remaining window is sufficient. |
| `extend` | The original thesis still holds and a plausible retest falls outside the current expiry. Give the proposed UTC expiry and the session or event that justifies it. Avoid rolling expiry on every candle. |
| `move` | A new swing, retest, or value-area shift gives the same thesis a better anchor. Give old and proposed prices, their difference, and recheck trigger geometry and room to target. Keep the original expiry unless a separate reason supports changing it. |
| `cancel` | The thesis is invalidated, superseded, or duplicated. Give the evidence and any condition for a future replacement. |
| `wait_confirmation` | Processing, pending, open, cancellation, or reconciliation state makes a Line adjustment premature. Leave these Lines to the worker and trade manager. |

Record each decision in `existing_lines` with `id`, `direction`, `price`, `status`, `action`, and `evidence`. For changes add `proposed_price` or `proposed_expires_at_utc` as applicable. Treat these as review proposals. Any change that must happen before a new Line can coexist is a prerequisite, so keep the new candidate on watch until the prerequisite is confirmed. If `lines_truncated` is true, record that the review is incomplete and defer new proposals until the active list can be reconciled.

## 3. Find missing zones after reviewing existing Lines

1. Scan both sides of the current close. Look beyond the nearest swing and consider deeper zones that would matter if the first level fails. On H1 and M15, consider swing clusters, range edges, origins of strong moves, support/resistance flips, failed breakouts, and sweep-and-reclaim setups. These are prompts for exploration. Compare other price-based hypotheses when the supplied data supports them.
2. Start with the H1 structure and identify the most relevant confirmed swing or range boundary. Use M15 to pick the anchor and assess the retest. When a candidate goes against the local H1 structure, require an observed M15 break and reclaim or a clear rejection to justify it. Use EMA, POC/VAH/VAL or Fibo for confluence after the price reaction is established. Compare the original reaction, later tests and the next opposing structure. A distant zone is worth listing when it represents a distinct scenario.
3. Compare each candidate with the existing Lines in its price band. Use swing and value-area boundaries and the current M15 ATR to judge overlap. If an existing Line covers the same thesis, keep or propose adjusting that Line. For opposite directions in one band, compare the actual worker triggers. Propose both only if each side requires distinct, observable confirmation that the worker can enforce. Otherwise keep the stronger thesis and put the other on `watch` with a concrete condition and the conflicting Line ID.
4. Classify candidates as `propose`, `watch`, `keep_existing`, or `reject`. Rank additions by evidence, reaction quality, room to opposing structure, and clarity of invalidation. A new candle alone does not justify another Line. Choose a precise anchor and explain the difference from the closest alternative.
   Check `recent_line_history` before proposing a level. If a cancelled or expired Line covered the same zone and thesis, identify it and require a material new market event after its recorded update to justify recreating it. An empty active list or the passage of time is insufficient. If the cancellation reason is unknown, leave it unknown and explain the new evidence independently.
5. Return `NO_ACTION` if no zone is good enough to propose. A new Line does not require a reaction on the just-closed candle.

## 4. Configure each Line

Use these exact `LineConfig` fields. Give a short reason for each departure from the trader's profile or the bot defaults.

| Purpose | Configuration and behavior |
|---|---|
| Recovery size | Start with `recovery_mode: session_price`. Default thresholds in XAUUSD price units: Asian 8, London 7, London–NY 12, New York 10. Use `recovery_price_by_session` to adjust a particular session or `recovery_mode: price` with `recovery_price` for a fixed threshold. Use `average_body` with `recovery_ratio` and `body_period` if the thesis explicitly depends on recent candle bodies. |
| Độ trả giá | `limit_offset` is the discount in XAUUSD price units from the trigger close. Positive means buy below the close for LONG or sell above for SHORT. Zero allows market entry in the price modes. The worker can calculate an automatic discount in `average_body` mode. Choose a positive offset only when a retracement level is visible and still leaves the entry on the valid side of the estimated wick stop. |
| SL | `stop_buffer_atr` adds a multiple of M15 ATR beyond the signal low for LONG or signal high for SHORT. The default buffer is `0.1`. `min_stop_price` defaults to `8` price units and `max_stop_h1_atr` to `1.0`. The worker applies the cap before the floor. Use H1/M15 ATR to explain any change, and label any SL price shown before the trigger as an estimate. |
| TP | Use `target_mode: fixed_rr` and one of the supported `risk_reward` values: 1.5, 2, 2.5 or 3. Check that the estimated target has room before opposing structure. Use `wave_safe` or `wave_base` only when the supplied wave evidence supports the worker's rules. |
| Duration | Use `trade_sessions` with the API IDs `asian`, `london`, `london_ny`, `new_york`, or `off_hours`. Session Price excludes `off_hours`. `expires_in_minutes` is a proposal field outside `config`. `limit_ttl_minutes` belongs inside `config` and controls a pending order after a trigger. The worker also caps pending expiry at the Line's expiry. |

Use positive ATR(14) for H1 and M15 when adjusting ATR-based settings. For each proposed Line, report an illustrative entry, SL, TP, the first unbroken opposing level, and the room between TP and that level. Base the scenario on the configured recovery and offset and observed price structure. Classify it as `watch` if the target meets or crosses that level, or if clearance depends on a narrowly chosen hypothetical close. Use the worker's pricing rules and label the geometry as an estimate. Final execution levels depend on the actual trigger and broker data.

## 5. Interpret a reaction on an existing Line

- Review against the worker's current trigger: touch of the Line, directionally valid candle body, close on the reclaim side and enough recovery. Calculate LONG recovery as `close - low` and SHORT recovery as `high - close`. Reject doji and cases where both directions meet the configured threshold. For Session Price, use the candle-open session. Label a body cross when the candle opens and closes on opposite sides. The worker also accepts a qualifying wick touch. If a thesis specifically requires a body cross or a second retest, keep it on watch until that prerequisite is observed, since this requirement cannot be saved in LineConfig.
- A Draft is inert. For an Armed Line, only a candle closed strictly after `armed_at` can qualify. The worker still checks session, expiry, spread, risk and the account's execution slot. Multiple Lines can wait together without implying multiple simultaneous orders on one account. Use Line details to verify worker state instead of declaring a fill from OHLC.

## 6. Output and permissions

Return `candle_close_utc`, `decision` (`SKIP`, `NO_ACTION` or `PROPOSE_LINES`), `reason`, the completed `existing_lines` review, and a ranked `proposals` array for new Lines only. Return `NO_ACTION` with the review and an empty `proposals` array when only existing Lines need attention. Each new proposal contains `direction` (`long` or `short`), `zone`, `price`, `evidence`, `invalidation`, `expires_in_minutes`, and `config`. In `zone_review`, explain the meaningful proposed, watch and rejected zones with timeframe/time or feature, anchor or reason to defer, and what would change the assessment. Report saved Draft IDs separately.

When the runner requires `details` to be a string, encode the structured review as a JSON object inside that string for every decision. Include `skill_version`, `existing_lines`, `proposals`, and `zone_review` in that object. Use empty arrays where applicable and omit Markdown fences.

Call `create_line_draft` only when the user explicitly requests a DEV write and the tool is available. Reuse a stable `request_id` for retries. Historical fixtures are analysis-only. In Demo arm mode, the runner can submit new proposals. Label expiry, price and cancellation changes as recommended until the dashboard confirms them. An invalidated Line may remain Armed, so explicitly surface that conflict and defer dependent proposals. For detailed worker rules and configuration limits, read `docs/24-line-reaction-v1.md` from the repository root.
