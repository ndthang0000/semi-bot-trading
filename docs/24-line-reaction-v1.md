# Line Reaction V1

Human-authored horizontal price segment, account scoped, independent of price zones.
Use Add Entity -> Add line buy / Add line sell. Click the first point, move
horizontally left (temporary dashed segment), then click the endpoint to save Draft.
The first point fixes price; endpoint time order is normalized. Esc cancels drawing.
Before the first click, Add line buy/sell shows the same cyan horizontal price
guide and price label as Copy Price, following the pointer. After the first
click, the full-width guide disappears; only the temporary Line segment remains
while the second endpoint is placed.
The guide hides on pointer leave and clears on cancellation or tool changes.
The Zones tab in the right inspector opens automatically and groups these entries
under Reaction Lines, separately from Price Areas. Edit Draft config/accounts,
save, then Arm explicitly. Execution starts at server arm time, never at a drawn
past time. The future right endpoint (`visual_end`) is the execution expiry.
Line Prices show recovery ratio, configured minimum entry offset, TP in R (with
Wave mode when selected), and remaining expiry instead of the account count.
The summary includes remaining expiry on the same row and wraps on narrow panels.
Line Prices stay compact until selected; configuration and lifecycle actions are
shown only in the selected line detail.
Draft lines use a dashed stroke; Armed and later lifecycle states use a solid
stroke. Selecting a Draft or Armed line on the chart reveals left/right handles.
Dragging either handle changes the visible duration and refreshes execution expiry.
Draft/Armed prices can be edited with the pencil beside Price in Line Detail
and saved explicitly. A selected chart Line can be dragged vertically without
moving its endpoints; Arrow Up/Down changes price by 0.5 outside text inputs.
Escape or pointer cancellation abandons a price drag. Price changes on Armed
groups reset armed_at for all members and clear the signal; candles already
closed at the edit time cannot trigger. A worker claim checks updated_at inside
its transaction so a signal evaluated before an edit cannot reserve the group.
Executing/Pending/Open prices remain locked.
Line Detail shows the remaining duration and absolute expiry read-only. Traders
change expiry by dragging the right endpoint on the chart.
Escape clears the selected line and closes Line Detail. Clicking elsewhere in the
chart also clears it. Delete/Backspace asks for confirmation before cancelling the
selected line group. Draft uses a thinner dashed stroke than Armed.
One visible line is one logical setup shared by its selected accounts. New Drafts
select every online worker account by default; offline accounts remain visible and
can be selected explicitly. The database keeps one execution row
per account under a shared `client_group_id`, preserving independent worker state
and the one-concurrent-trade-per-account guard. Direction is fixed by Add line
buy/sell and cannot be changed in Line Detail. Remaining expiry is shown in hours
for H1 planning. Dragging the future `visual_end` changes expiry while preserving
the beginning of the line.
Line Prices, line overlays, Add line buy/sell and the required Structure + ZigZag
layer are scoped to the Line Reaction V1 playbook selection.
Legacy lines without visual endpoints retain the original arm/expiry span. Draft is inert. No backdating,
zone/bias/macro/structure entry filters or London-NY restriction.
Global switch: [strategy.playbooks.line_reaction_v1] enabled = true.

## Temporary sole-playbook focus

Line Reaction V1 is currently the only enabled playbook. Zone Reaction V2,
SR Breakout V1, Liquidity Sweep V1, Manual AI V1 and H1 Impulse Retest V1 are
paused through their `enabled = false` switches in `config/trading.toml`. The
dashboard normalizes saved playbook selections back to Line Reaction V1 and
shows the paused playbooks as disabled, so an older browser selection cannot
silently reactivate them. Existing filled positions keep their normal management;
unfilled Manual AI/H1 Impulse plans follow the verified cancellation lifecycle.

## Trigger

Each Line selects recovery_mode: session_price (default for new Lines in the UI),
price (fixed-price option) or average_body (legacy/backend fallback). Line Detail
keeps the sliding Average body/Price switch and provides Fixed/By session choices
inside Price. Both price modes hide the baseline-period input while preserving its
value for switching back. Fixed Price requires close-low (long) or high-close
(short) >= recovery_price, default 8 price units, UI step 0.5. Session Price resolves
the threshold from the signal M15 candle open time: Asian 8, London 7, London-NY 12
and New York 10. The resolved session and threshold are frozen in signal_json so a
later session transition cannot reinterpret an executing or pending setup. Both directions
meeting the threshold rejects the candle, including equality. Body baseline
is informational only in either Price mode; ATR and other trigger guards still apply.
Price modes use only manual Dis: zero means market, positive means limit.
Automatic recovery-ratio discounting is disabled in these modes. Existing Lines
without these fields retain average_body behavior.

M15 closed candles only. Candle close > armed_at; the candle forming when the
Line is armed may qualify, but only after it closes. Candles closed before or
exactly at Arm are never eligible, even if still fresh or inside the drawn span.
The forming candle's full OHLC is evaluated; its touch may precede Arm.
Close must be available now,
trigger younger than 15 minutes, line unexpired. Require low <= line <= high,
correct body direction and close strictly on the reclaim side.
Shared close_extreme_recovery_metrics compares close-low (long) or high-close
(short) to the exact preceding 20 candle bodies. The default ratio is 2.0 and
the trader-configurable range is 1.0–10.0;
configurable period. If BOTH directions pass the threshold, reject the candle,
including equality. Missing/zero baseline, missing ATR, doji and stale signals fail closed.

Each Line stores its own multi-select `trade_sessions`. New Lines default to Asian
00:00–07:00, London 07:00–12:00, London–NY 12:00–17:00 and New York 17:00–21:00.
Off-hours 21:00–24:00 is disabled in the default Session Price profile. The worker only
accepts a recovery and sends a new order inside a selected session. An unsubmitted
signal is cleared when its session ends; a confirmed pending limit is cancelled so
it cannot fill in an unselected session. Filled positions keep normal management.
Adjacent selected windows are merged, including Off-hours into the following Asian
session. Selecting all sessions therefore provides continuous coverage without
shortening limit TTL at the individual session boundaries. The API session catalog
is the source used by the Line Detail UI for names and UTC times.

## Entry, SL and expiry

ATR period 14, M15/H1 closed data snapshotted at trigger.
Structural SL = low - 0.1 ATR M15 (long), high + 0.1 ATR M15 (short).
Manual offset defaults to zero. With recovery below 3x and manual offset zero,
enter market. A positive manual offset always requests a limit and represents
the minimum discount from the frozen trigger close.

Recovery >=3x always enables automatic discounting. Recovery size is close-low
for long and high-close for short. Retracement starts at 20% for 3x, increases
10 percentage points per additional recovery ratio, and is capped at 45%.
Automatic offset is recovery size multiplied by that retracement, with no ATR
cap. Effective offset is the larger of the manual and automatic offsets. Limit
= trigger close - offset (long) or trigger close + offset (short). Offset is
expressed in price units, not points/pips, and does not follow the later broker
quote.

Final distance = max(min_stop_price, min(distance from final entry to wick SL,
configured Max SL / ATR H1)). The default maximum is 1.0 ATR H1; the UI still
allows adjustment up to 1.2.
The default min_stop_price is 8 price units, applied after the ATR cap and final
market/limit entry calculation. This floor takes precedence when the ATR cap
is below 8. TP, wave feasibility, lot sizing and BE thresholds use the widened
distance; account risk remains unchanged. Metadata records the distance before
and after the floor and the additional buffer. Existing filled/pending orders
are not retroactively widened.
SL can therefore lie inside the trigger wick, recorded as atr_cap metadata.
Invalid-side limit, crossed structural stop or nonpositive risk: no order.
Reprice before sizing with this formula; don't use generic adverse-drift SL shifts.
The frozen trade metadata records manual, automatic and effective offsets,
recovery ratio/size and the retracement fraction for later analysis.
Recheck the selected session, spread and market SL cap immediately before sending.
Actual fills can still slip.

TTL = min(line expiry, signal close + pending TTL, default 60 minutes).
Unsent signals waiting for spread/news/risk gates expire after 15 minutes.
Pending orders already sent retain their TTL.
MAX_SPREAD_PRICE is checked by the executor and again immediately before market send.
All account, weekend, mandatory news, position and daily-risk gates remain. When
the weekend no-new-trades cutoff blocks a signal, the executor queues one
deduplicated Telegram execution alert per account and Line; no broker order is
created.

## TP, partial and risk

Fixed RR: 1.5, 2, 2.5 or 3. Wave Safe/Base reuse H1 Impulse calculations on confirmed H1
structure available at signal close. Require >=3 same-direction completed legs.
Explicit wave mode with missing evidence or target below 2R blocks entry.
Wave reward is capped at the selected 1.5/2/2.5/3R. Wave evidence is frozen at trigger.
Risk: approved-plan policy, 0.75% fund / configured account risk for personal, sized from final geometry.
Partial defaults OFF, with trigger R = 1 and close fraction = 0 for new Lines;
optional partial/BE is locked per-line metadata. A selected
fraction of zero is the break-even-only mode: at the configured R trigger the
worker preserves the full position and moves its SL to entry. Zone Reaction
account partial settings never overwrite it.

## Lifecycle and concurrency

Draft -> Armed -> Executing (reserved) -> Pending/Open -> Closed.
Cancelled/Expired/Failed are terminal. One execution attempt per line.
After `pending_intent_grace_minutes` (default five), an interrupted `pending`
intent is checked against active MT5
bot exposure for the symbol. If MT5 confirms there is no bot position or pending
order, the attempt becomes Failed and releases the account slot without retrying.
If exposure exists or MT5 cannot confirm state, it becomes
`reconciliation_required`, retains the reservation, and shows an explicit error.
The worker keeps checking and releases the slot only after active bot exposure is
gone. Unknown broker intents are never blindly retried.
SQLite unique partial index on account_label for executing/pending/open/cancel_requested/
reconciliation_required serializes Line Reaction exposure per account across
symbols/worker processes.
Intent existence is rechecked inside BEGIN IMMEDIATE before persistence.
Multiple armed lines may wait. A trigger reserves every available member of the
same logical Line group in one transaction, so selected accounts execute the same
frozen signal and Line config. If any selected account is already reserved by an
executing, pending, open, cancel-requested or reconciliation-required Line, the
whole new group keeps waiting. This prevents workers from choosing different
overlapping Lines with different TP/partial settings on the same recovery candle.

Expiry/cancel removes confirmed pending orders only, never filled/unknown positions.
GTC fallback needs worker polling; cancellation is delayed/offline when worker is off.
Fund news hard guards take priority. Filled trades retain normal SL/TP/partial handling.

## Storage/API and scope

line_reaction_plans stores account/direction/price/config, shared client_group_id, lifecycle, timestamps,
signal/ATR/wave snapshot and last_error. Additive migration runs at startup.
Create requests carry a client-generated idempotency key so a successful POST is
not duplicated when the following refresh fails. Removing an account from a Draft
or Armed group marks its member row cancelled and removed while retaining the row
for audit.
GET /api/line-reactions returns at most 20 logical Line groups with all account
members for each group, prioritizing non-terminal Lines before recent history. POST
/api/line-reactions; POST
/api/line-reactions/{id}/arm or /cancel.
PATCH /api/line-reactions/{id} updates Draft or Armed groups. Once any member is
Executing/Pending/Open, geometry and config are locked to avoid changing a plan
during broker submission.
Authenticated API, registered accounts and configured symbol only.
Trades carry playbook line_reaction_v1 and appear in trade filters/inspector.
FTMO and Exness executions from the same logical Line expose the shared
`client_group_id` as their review `execution_group_id`. Review Queue therefore
shows one setup, prefers FTMO as its representative, and one FTMO review completes
the setup while retaining separate per-account execution and P&L details.
This version supports live execution and pure evaluator tests. Historical backtest
engine does not simulate human-created line histories. Replay hides live creation.

## Local MCP on DEV

The MCP connects to the DEV API over loopback. In the PowerShell window used
to start the DEV API, set `LINE_REACTION_AGENT_TOKEN` to a random secret of at
least 32 characters and `LINE_REACTION_AGENT_ACCOUNT` to the authorized account
label. The API uses the symbol from `trading.toml`. Set
`LINE_REACTION_AGENT_ALLOW_DRAFTS=true` in the DEV API process to allow Draft
creation. Restart the DEV API after changing these settings.

In a separate PowerShell window in the DEV checkout, install the optional MCP
dependencies and provide the same token to Codex:

```powershell
.\.venv\Scripts\python.exe -m pip install -e '.[mcp]'
$env:LINE_REACTION_AGENT_TOKEN = Read-Host 'DEV agent token' -MaskInput
$devRoot = (Get-Location).Path.Replace('\', '/')
$mcpArgs = ConvertTo-Json -Compress -InputObject @(
    '-m', 'semi_bot_trading.line_reaction_mcp', '--api-url', 'http://127.0.0.1:8001'
)
codex -c "mcp_servers.line_reaction.command='$devRoot/.venv/Scripts/python.exe'" `
      -c 'mcp_servers.line_reaction.env_vars=["LINE_REACTION_AGENT_TOKEN"]' `
      -c "mcp_servers.line_reaction.args=$mcpArgs"
```

The default server exposes context, closed candles, scoped Line details and
`get_trade_details` by internal trade ID or MT5 ticket. Trade details include the
worker's persisted SL and partial history, linked Line, and queued management
commands. For the USD demo worker, the expanded snapshot includes recent closed
or cancelled Lines and a matching ticket-level broker record when captured
within the last 60 seconds. That broker record includes pending order expiry,
volume, entry, SL and TP. A missing broker record calls for reconciliation.

Add
`'--allow-draft-writes'` to the end of the argument array on DEV to expose
`create_line_draft`. Supply a stable `request_id` for each proposal and reuse that
ID for retries. The API also checks its own write switch and scopes request
IDs by symbol and account. Omitting `config` uses Session Price recovery. The
tool creates a normal chart-visible Draft with an expiry; arming and cancellation
remain available through the existing dashboard workflow.

`get_line_reaction_context` exposes data age and freshness for the closed M15
candle, quote and worker heartbeat. `analysis_ready` requires a closed M15 candle
at most 15 minutes old, a quote and heartbeat at most 60 seconds old, an
online worker and a positive ATR(14) on M15 and H1. The API exposes the
reasons analysis is blocked in `analysis_blockers`.

### DEV runner and Codex history

From the DEV checkout with the API listening on loopback port 8001 and a signed-in
Codex CLI, run one review, enable polling, or view the journal:

```powershell
.\.venv\Scripts\python.exe -m semi_bot_trading.line_reaction_runner
.\.venv\Scripts\python.exe -m semi_bot_trading.line_reaction_runner --watch
.\.venv\Scripts\python.exe -m semi_bot_trading.line_reaction_runner --recent
```

The runner gets the token from the environment or `.env.api`. It checks the
latest M15 close every 10 seconds in watch mode. For an eligible run, it requests
one expanded snapshot with up to 600 closed M15 candles and 300 closed H1
candles. The candle histories end at the selected M15 close. Current quotes
and worker state come from the time of the snapshot.

- `swing_zigzag` includes persisted swing highs and lows on both timeframes, plus
  the alternating ZigZag points. The confirming candle must have closed by
  the selected M15 close.
- `ema` includes the last 12 EMA 34 and EMA 200 samples per timeframe. Calculation
  uses up to 1,000 earlier warm-up candles per timeframe. These bars are used
  on the server and stay out of the payload.
- `volume_profile` includes the previous and current broker day profiles from
  closed M1 tick volume, using the dashboard's range and profile logic. It
  contains POC, VAH, VAL and 24 price rows with a 70% value area. A profile
  reports `unavailable` with a reason if its M1 data or session boundary is missing.
  Raw M1 candles stay on the server.

The runner
uses `trade-manager` when a Line Reaction position or pending order exists
and `line-reaction-operator` when there is no bot exposure. If worker counts
disagree with records or another playbook has exposure, the runner waits.

`var/line-reaction-agent.sqlite3` keeps the snapshot, result and Codex
`thread_id` per account, symbol and M15 close. A stale candle is skipped,
missed candles are not backfilled, and a started run is not automatically
retried after interruption. The Codex session is persistent. Reopen it with
`codex resume <thread_id>` under the same Codex profile.

The runner only reads the trading API. It offers proposals for human review.
It starts manually and has no scheduled Windows task.

### Demo account on the home deployment

Use a separate account label for the Exness USD demo. Set
`MT5_REQUIRE_USD_DEMO=true` in its worker environment. The worker verifies the
connected MT5 login, server, demo mode and USD currency before execution and
focuses its automatic entries on Line Reaction.

Set `LINE_REACTION_AGENT_DEMO_LOGIN` and `LINE_REACTION_AGENT_DEMO_SERVER` in the
backend environment alongside the agent account label and token. The Windows
task `SemiBotTrading-CodexDemoAgent` is disabled on LIVE. Its launcher
`scripts/run-home-codex-agent-task.ps1` exits before starting Codex unless
passed `-EnableDemoAgent` explicitly. When opted in, the runner uses
`--arm-demo --interval-minutes 30 --api-url http://127.0.0.1:8000` and calls
Codex for M15 candles closing at :00 or :30. The MT5 worker
keeps evaluating every eligible M15 candle. For a structured
`PROPOSE_LINES` decision, it validates each proposal and submits it to the
scoped demo API. The API creates and arms the Line atomically. It requires a
fresh matching USD account snapshot, an enabled worker with no bot exposure,
and the current closed M15 candle. A matching active Line or a stale candle can
prevent arming. The journal records API results alongside the Codex decision.
The model receives no API token or broker credentials. Trade-manager decisions
continue to be proposals and use a machine-readable JSON review. The runner
links successfully armed proposals from its journal to later snapshots by
Line group ID. This restores the original zone, evidence and invalidation for
AI-created Lines. The Line operator returns structured `existing_lines`,
`proposals` and `zone_review` fields. The journal derives
`has_line_adjustments` from `move`, `extend` and `cancel` recommendations.
`NO_ACTION` means there are no new Lines, and may contain those recommendations.
Historical entries with JSON in `details` still supply Line origins. The
runner checks that the review matches the selected candle and covers every
Draft and Armed Line in the snapshot. It rejects new proposals when the Line
list is truncated. Existing Line adjustments are advisory.
The worker applies normal entry and risk gates to future reactions on armed
Lines, including qualifying wick touches.
