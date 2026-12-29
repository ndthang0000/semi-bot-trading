# Line Reaction V1

Line Reaction turns an XAUUSD price level into an account-scoped plan. The MT5
worker waits for a closed M15 candle that touches the level, closes on the
reclaim side and meets the Line's recovery threshold.

| Workflow | Line source | Where to inspect it |
|---|---|---|
| Dashboard trading | Draw a level, configure it and Arm it | Line Prices and Trade History |
| Offline research | Generate Lines from confirmed H1 swings | HTML report, trace and saved runs on DEV |
| Codex review | Review Lines and market data from an API snapshot | Agent journal and Codex session |

The scheduled Codex Demo task on LIVE is disabled. The MT5 worker can still
act on previously Armed Lines. See [reviewing order outcomes](#reviewing-order-outcomes)
and [backtesting on DEV](#backtesting-on-dev).

## Draw and Arm a Line

Use Add Entity → Add line buy / Add line sell. Click the first point, move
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
its transaction so a signal evaluated before an edit cannot reserve that account's Line.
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

## Playbook scope

Line Reaction V1 is enabled in `config/trading.toml`. Zone Reaction V2,
SR Breakout V1, Liquidity Sweep Reclaim V1, Manual AI V1 and H1 Impulse Retest V1
are disabled there. The dashboard defaults to Line Reaction and also exposes
Quick Order as a separate workflow. The Exness USD Demo worker focuses its
automated strategy execution on Line Reaction. Filled positions continue to use
their applicable management rules.

## Trigger

Each Line selects recovery_mode: session_price (default for new Lines in the UI),
price (fixed-price option) or average_body (legacy/backend fallback). Line Detail
keeps the sliding Average body/Price switch and provides Fixed/By session choices
inside Price. Both price modes hide the baseline-period input while preserving its
value for switching back. Fixed Price requires close-low (long) or high-close
(short) >= recovery_price, default 8 price units, UI step 0.5. Session Price resolves
the threshold from the signal M15 candle open time: Asian 9, London 8, London-NY 12
and New York 10. The resolved session and threshold are frozen in signal_json so a
later session transition cannot reinterpret an executing or pending setup. Both directions
meeting the threshold rejects the candle, including equality. Body baseline
is informational only in either Price mode; ATR and other trigger guards still apply.
Price modes use only manual Dis: zero means market, positive means limit.
Automatic recovery-ratio discounting is disabled in these modes. Existing Lines
without these fields retain average_body behavior.

The Line type determines the order side. A Buy Line always submits BUY and
defaults to waiting for Recovery Long. A Sell Line always submits SELL and
defaults to waiting for Recovery Short. Selecting the other input means a Buy
Line waits for Recovery Short before submitting BUY Market, and a Sell Line
waits for Recovery Long before submitting SELL Market. The worker freezes the recovery direction and the
latest H1 ATR(14) available at signal close. The stop is one H1 ATR from the
Market entry quote, rounded toward the entry to respect the ATR cap. The
target defaults to 2R and uses the rounded stop distance. Opposite recovery
has its own R:R setting and uses a fixed R target. The journal shows both
the recovery direction and the executed side.

Both accepts either M15 recovery direction. A qualifying candle uses the same
entry and exit rules as the corresponding single-direction setting. The Line
keeps its BUY or SELL side, and its signal records which recovery triggered it.
The single-ended recovery rule still rejects candles that pass both thresholds.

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
including equality. A missing or zero body baseline blocks Average Body recovery.
Missing ATR, doji and stale signals block eligibility in all recovery modes.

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
In the default `prior_m15_extreme` mode, Line Reaction uses five closed M15
candles including the trigger and its four predecessors. LONG uses the
lowest low minus the M15 ATR buffer (default 0.1 ATR). SHORT uses the
highest high plus the buffer. `lookback_bars` counts only the preceding bars.
This mode needs all four preceding candles. Uncheck the SL option on a Draft
or Armed Line to use `trigger_wick`, which anchors the stop to the trigger
candle low for LONG or high for SHORT, plus the same outward ATR buffer.
Both modes store the selected price and time in `stop_anchor`.
On Bid candles, a short closes at Ask, so pricing adds the observed spread
to the short structural SL before evaluating the distance limits. Long
stops use the Bid level directly. The backtest uses its configured quote basis
and simulated spread for the same conversion. Trade metadata records the
conversion as `stop_quote_offset`.
In either Price mode, `Dis = 0` initially requests Market and a positive value
requests Limit. In Average Body mode, a zero effective discount initially
requests Market. A positive manual discount sets the minimum distance from
the frozen trigger close.

Only Average Body mode enables recovery-based automatic discounting from 3× recovery. Recovery size is close-low
for long and high-close for short. Retracement starts at 20% for 3x, increases
10 percentage points per additional recovery ratio, and is capped at 45%.
Automatic offset is recovery size multiplied by that retracement, with no ATR
cap. Effective offset is the larger of the manual and automatic offsets. Limit
= trigger close - offset (long) or trigger close + offset (short). Offset is
expressed in price units, not points/pips, and does not follow the later broker
quote.

Max SL defaults to and is capped at 1.0 ATR H1. Older settings such as 1.2
are treated as 1.0 when pricing new orders.
If the entry would require a wider stop, keep the structural SL and use a
retracement Limit: `SL + Max SL` for LONG and `SL - Max SL` for SHORT.
A Market request can therefore become a Limit in any recovery mode. The
worker keeps the Limit intent during execution retries. If the quote has
already reached the intended Limit, it skips sending on that iteration.
Existing limits that already fit Max SL keep their entry.

Min SL defaults to 0.618 ATR H1. Both limits use the H1 ATR frozen at the
signal close. It can widen a short distance outward
from the structural SL. If Max SL is below Min SL, or the Limit is invalid for the
broker quote or structural SL, no order is sent. TP, wave feasibility, lot
sizing and BE thresholds use the resulting distance. Previously sent orders
keep their original geometry.
Reprice before sizing with this formula; don't use generic adverse-drift SL shifts.
The frozen trade metadata records manual, automatic and effective offsets,
recovery ratio/size and the retracement fraction for later analysis.
The worker rounds Limit, SL and TP prices to the broker's tick size before
sizing. Before sending it rechecks the selected session, spread and stop
distance. A Market order uses the last approved quote and is skipped if that
quote increases the distance to SL beyond the distance used for sizing.
The worker also rechecks that a Max SL retracement Limit is still pending at
the current quote. Actual broker fills can slip.

A pending Limit expires at the earliest of Line expiry, the signal close plus
pending TTL (default 60 minutes), or the end of its contiguous selected session.
Unsent signals waiting for spread/news/risk gates expire after 15 minutes.
Pending orders already sent retain their TTL.
MAX_SPREAD_PRICE is checked by the executor and again immediately before market send.
All account, weekend, mandatory news, position and daily-risk gates remain. When
the weekend no-new-trades cutoff blocks a signal, the executor queues one
deduplicated Telegram execution alert per account and Line; no broker order is
created.

## TP, partial and risk

Fixed RR options are 1.5R, 2R, 2.5R and 3R. New dashboard Lines default to 2R.
The DEV backtest profile defaults to 2.5R. Wave Safe/Base reuse H1 Impulse
calculations on confirmed H1
structure available at signal close. Require >=3 same-direction completed legs.
Explicit wave mode with missing evidence or target below 2R blocks entry.
Wave reward is capped at the selected 1.5/2/2.5/3R. Wave evidence is frozen at trigger.
The worker sizes risk from final entry and SL using the personal account
configuration or 0.75% for supported prop profiles. The current Exness USD Demo
setup has 1% risk per trade, a 5% realized daily loss limit and a four-order
daily limit. The personal risk budget is reduced when the remaining daily
allowance is smaller.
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
Multiple Armed Lines may wait. The worker processes its account's rows by
creation time and then ID. Retired accounts are excluded from the claim.
Each worker evaluates and reserves only its own account's Line, and freezes the
signal on that row. A busy account continues to wait under its own exposure
guard. Other accounts in the same group can act on the candle independently.

Expiry/cancel removes confirmed pending orders only, never filled/unknown positions.
GTC fallback needs worker polling; cancellation is delayed/offline when worker is off.
Fund news hard guards take priority. Filled trades retain normal SL/TP/partial handling.

## Storage/API and scope

### M15 Recovery playbook

`m15_recovery_v1` uses one shared configuration per symbol in Playbooks → M15
Recovery. Select the playbook in Realtime to reveal the M15 Recovery tab
beside Zones. Each Recovery Long/Short → BUY/SELL case has its own
threshold, sessions, entry mode, stop/target settings and pending Limit TTL.
Save without selecting accounts. Arm captures the checked execution
accounts for one timed session. Apply updates the shared settings for all active
workers without extending the session. Stop ends the entire session. Account
risk controls remain independent. On upgrade, the most recently updated legacy
profile seeds the shared settings. Active legacy sessions retain their own
parameters until stopped or expired. The chart playbook selector
only controls visibility. Use Dừng to stop scanning and cancel unfilled Limits
belonging to the previous Arm. Existing positions continue with their broker
SL/TP and configured management.

The worker requires the M15 candle to open at or after Arm and close less than
15 minutes ago. Arming at 19:02 skips the 19:00 candle. The earliest eligible
close is 19:30. Same-direction structural stops use the trigger and four
preceding candles. It shares Line Reaction's recovery thresholds and rejects candles
that exceed both sides' thresholds. Same-direction Auto uses the existing
structural SL and Limit retracement logic. Explicit Market is skipped when the
structural stop exceeds the cap. Opposite-direction cases use a 1 H1 ATR stop
and fixed R target measured from their entry, including for Limit. Pending
expiry is the earliest of the case TTL from signal close, the selected session
end and Arm expiry.

The worker uses the shared broker execution and account risk gates. SQLite
reserves at most one active attempt per account and symbol, and consumes a
matched M15 close at most once even across restarts. If broker intent cannot
be confirmed, the worker retains the reservation while reconciling.
Apply invalidates unsent signals from the prior configuration. Existing orders keep
their original deadlines. A retry retains the first Limit entry. Invalid geometry
ends the signal. Stop requests cancellation and blocks re-arming the affected
account until the worker confirms the outcome. A Limit can still fill while
cancellation is outstanding. The panel shows the earliest of the signal TTL
for the Limit, the selected session end and the Arm deadline in UTC.

### Line Reaction storage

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
Replay hides live Line creation.

## Reviewing order outcomes

| Line state | What to check |
|---|---|
| Armed | Verify account execution, expiry and session. Open the closed M15 candle and check touch, body direction, reclaim and both recovery distances. |
| Executing | The worker reserved a signal. Check Line Detail and execution events for spread, risk, geometry or session blocks. An unsent signal can expire after 15 minutes. |
| Pending | Verify the MT5 order ticket, Limit price and effective expiry. Cancelling the Line requests cancellation of a confirmed pending order. |
| Open | The worker continues management of the filled trade. Line expiry does not flatten a position. |
| Reconciliation required | Compare the persisted execution request with MT5. The account slot stays reserved while the worker reconciles broker state. |

## Backtesting on DEV

The `line-reaction` engine uses the production trigger and pricing functions
with a simulated USD account. The current profile uses `h1-fibonacci` on
confirmed H1 ZigZag legs larger than `min_wave_size`. An up leg creates
LONG Lines at retracement 0.5 and 0.618. A down leg creates SHORT Lines at
those levels. Both use `end − (end − start) × ratio` and are eligible from the
end swing's confirmation. Each Fib Line uses the wave start for breakout
invalidation. The two levels on the same wave can coexist. Use
`--line-source h1-swing` to create SHORT at swing high minus `price_offset`
or LONG at swing low plus `price_offset`. Edit
[the TOML profile](../config/line-reaction-backtest.toml) for offset, expiry,
recovery, SL, TP, spread and slippage. Use `--line-config` for a separate
profile. Explicit CLI flags override their corresponding TOML fields.

- The H1 swing window comes from `config/trading.toml` (currently four bars
  on each side). A Line is armed only after the rightmost H1 bar closes.
  The M15 candle closing at the same timestamp cannot trigger that Line.
- The Fibonacci source uses ZigZag extremes. The swing source uses the same
  filter when `require_stronger_same_side` is enabled. A lower or equal high after a confirmed high,
  or a higher or equal low after a confirmed low, produces no Line until an
  opposite swing resets the comparison. A more extreme pivot is eligible from
  its own confirmation. Previously armed Lines keep their normal lifecycle.
  The trace records filtered pivots as `line_swing_skipped`.
- The profile uses M15 execution, 2.5R and Market entry. The maximum
  Line age comes from `expiry_hours`. A positive `limit_offset` simulates Limit. A run starts flat and
  generates its own Lines from swings. Previously saved chart Lines are
  outside this simulation.
- Expiry is the maximum Line lifetime. The adverse side is below the source
  swing low for LONG and above the source swing high for SHORT. The engine
  invalidates a Line if a closed H1 bar reaches `breakout_atr × ATR(14) H1`
  on that side (default 1 ATR), or if `breakout_closes` consecutive H1 bars
  close on that side after Arm (default 2). A time gap or a close that returns
  to the swing boundary breaks the sequence. Each rule can be disabled
  independently with zero. This invalidates Armed Lines, unsent signals and
  unfilled Limits. Filled trades keep their original SL/TP. H1 invalidation
  takes priority over the M15 trigger at the same close.
- If a new same-direction Line is within `overlap_atr × ATR(14) H1` of an
  existing working Line, the current Line keeps its expiry and the engine
  skips the new one. The default is 0.35 ATR. Opposite directions can
  coexist. Set either multiplier to zero to disable the corresponding rule.
  Both events appear in the trace as `line_invalidated_breakout` and
  `line_overlap_skipped`.
- Spread is fixed unless an account is selected for observations. The
  simulator uses a same-account observation no more than 60 seconds old
  at the execution bar open and falls back to configured spread when
  missing. Optional slippage uses a seeded adverse draw up to the
  configured amount. Limit fills respect the limit price.
- When the 16:50 New York overnight cutoff falls inside an M15 bar, the
  simulator uses M1 candles through the cutoff when available. If any are
  missing, it closes the position or cancels the pending order using the M15
  open as an early approximation. The report counts those approximations
  under `overnight_m15_open_fallbacks`.
- The simulator skips entries when the minimum lot exceeds the remaining
  risk budget and counts them under `entry_gate_min_lot_attempts`.
- The simulator flags ambiguous same-bar outcomes and uses a conservative
  fill/exit policy. Results exclude commission, swap, historical news,
  latency, margin and broker rejects. Positions open at the end are
  reported separately. The optional JSON trace records each Line's
  lifecycle and the HTML reports the settings, counts, results and data limits.
  See [the M15 command](14-terminal-commands.md#backtest-dòng-line-reaction-trên-dev).

### Saved runs and Trade History

Simulation reads DEV SQLite in read-only mode. With `--persist`, the CLI
also saves the run to `backtest_runs` and simulated orders to `trade_orders`
with `source = 'backtest'`. Repeating the same run reuses its ID and avoids
duplicate orders. Different runs are saved alongside earlier ones. Omit
`--persist` if you only want a report.

Copy the **Backtest run ID** from PowerShell or the HTML. In **Chart → Trades**,
select **All accounts** and paste the ID into **Search trade ID**. Click a
trade to focus it on the chart. To keep the HTML reports side by side, use
a separate `--html-output` name per profile. Reusing an output name overwrites
that file. Saved runs remain in Trade History.

### Practice Replay

Open **Practice** from Realtime or Replay. Click a candle on the chart or use
**Select date or resume** to choose a UTC start or an existing session. Use
**Next M15** for one step or **Play** at the selected speed. Switching H1,
M15 or M5 keeps the same simulation cursor. Swing, EMA and broker-session
Volume Profile only use candles closed by that cursor.

Use the drawing toolbar to add Fibonacci Retracement or Trend-Based Fib
Extension. Drawings belong to the Practice session and can be read from all
supported chart timeframes. Use **Vẽ tạm** to keep new drawings only on the
chart while practising. New drawings in a finished session are temporary by
default. Use **Add entity → Line Buy / Sell** to place a
horizontal Draft with two clicks. The first endpoint is on visible history
and the second sets a future expiry. In **Line Prices**, adjust the Line's
price, expiry, recovery and order settings, then save and arm the Draft.
Practice uses Fixed RR with partial and break-even management disabled.

An Armed Line can be edited or cancelled, and an allocated signal or a pending
Limit can be cancelled before the fill. A filled position continues under its
simulated SL/TP. Practice skips automatic Swing/Fibonacci overlap and breakout
rules and uses the Line Reaction engine for triggers, pricing, spread and risk.

The server records decisions after the displayed M15 close. During an
active run, advancement is forward-only and a Line is eligible to
trigger on a later candle. **Kết thúc và lưu** freezes the decisions and
stores the simulated results as a backtest run. Use **Tải báo cáo HTML**
to export all closed trades and the decision log. **Sessions** lists saved and
in-progress sessions. In a finished session, use **Previous M15 / Next M15**
or select a trade to jump to its trigger and inspect the Line. Open positions
at the last step are reported separately.
Older in-progress sessions require confirmation to recalculate with the current
pricing rules. The saved actions and drawings carry over. Finished sessions
retain their saved results.

### Line lifecycle in Replay

In **Replay** with Line Reaction V1 enabled, select the saved run from the
Line Reaction run selector. A run saved with this version and `--persist`
includes its Line events, including Lines that expired or were invalidated
without a fill. Rerun earlier simulations with `--persist` to save their
events. Click a Line to see its Arm time, M15 trigger, submission, fill or
cancellation and the linked trade. Use M15 to see the trigger one candle
at a time.

The selected run supplies both the Line layer and Replay trade list. Only
events through the displayed candle's close are available. An open trade's
final P&L and exit remain hidden until the exit is reached. Replay Line
overlays are for review.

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

In this DEV workflow, the manually started runner reads the trading API and
returns proposals for review. The optional Demo arming mode is documented below.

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
