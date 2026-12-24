import { displayPlaybook } from "../lib/playbookLabel";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Ellipsis } from "lucide-react";
import { useEffect, useState } from "react";
import { authFetch } from "../api/auth";
import { useNavigationStore } from "../store/navigationStore";

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

interface TradeMeta {
  // top-level shortcuts (new trades)
  session?: string;
  macro_trend?: string;
  zone_type?: string;
  zone_source?: string;
  zone_detector?: string;
  h1_bias?: string;
  h1_regime?: string;
  confluence_count?: number;
  atr?: number;
  partial_take_profit?: {
    fraction?: number;
    done?: boolean;
    breakeven_applied?: boolean;
    closed_volume?: number;
  };
  // nested fallback (older trades)
  candidate_metadata?: {
    macro_trend?: string;
    zone_type?: string;
    zone_source?: string;
    zone_detector?: string;
    h1_bias?: string;
    h1_regime?: string;
    confluence_count?: number;
    atr?: number;
  };
}

interface TradeOrder {
  id: string;
  account_label: string;
  playbook: string;
  direction: string;
  side: string;
  status: string;
  entry_price: number | null;
  stop_loss: number | null;
  opened_at: string | null;
  closed_at: string | null;
  pnl: number | null;
  pnl_r: number | null;
  source: string;
  metadata: TradeMeta;
}

interface TradesResponse {
  trades: TradeOrder[];
  total: number;
}

// ---------------------------------------------------------------------------
// Data fetching
// ---------------------------------------------------------------------------

const ACCOUNT_TRADES_LIMIT = 1000;
const DEFAULT_ACCOUNT_LABEL = "FTMO 10K";
const ALL_ACCOUNTS = "__all__";

async function fetchAllTrades(accountLabel: string): Promise<TradeOrder[]> {
  const params = new URLSearchParams({
    limit: String(ACCOUNT_TRADES_LIMIT),
    backtest: "false",
    account_label: accountLabel,
  });
  const res = await authFetch(`/api/trades?${params.toString()}`);
  if (!res.ok) throw new Error("Failed to fetch trades");
  const data: TradesResponse = await res.json();
  return data.trades ?? [];
}

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

/** Read a metadata field — prefer top-level shortcut, fall back to nested candidate_metadata. */
function metaField(t: TradeOrder, key: keyof NonNullable<TradeMeta["candidate_metadata"]>): string {
  const top = (t.metadata as Record<string, unknown>)?.[key];
  if (top !== undefined && top !== null) return String(top);
  const nested = t.metadata?.candidate_metadata?.[key];
  if (nested !== undefined && nested !== null) return String(nested);
  return "unknown";
}

function getSession(openedAt: string | null): string {
  if (!openedAt) return "Unknown";
  const h = new Date(openedAt).getUTCHours();
  if (h < 7) return "Asian";
  if (h < 12) return "London";
  if (h < 17) return "London-NY";
  if (h < 21) return "New York";
  return "Off-hours";
}

function groupBy<T>(arr: T[], key: (item: T) => string): Record<string, T[]> {
  return arr.reduce(
    (acc, item) => {
      const k = key(item);
      (acc[k] ??= []).push(item);
      return acc;
    },
    {} as Record<string, T[]>,
  );
}

function winRate(trades: TradeOrder[]): string {
  const closed = trades.filter((t) => t.pnl_r !== null);
  if (!closed.length) return "—";
  const wins = closed.filter((t) => (t.pnl_r ?? 0) > 0).length;
  return `${Math.round((wins / closed.length) * 100)}%`;
}

function totalR(trades: TradeOrder[]): number {
  return trades.reduce((sum, t) => sum + (t.pnl_r ?? 0), 0);
}

function expectancy(trades: TradeOrder[]): string {
  const closed = trades.filter((t) => t.pnl_r !== null);
  if (!closed.length) return "—";
  return (totalR(closed) / closed.length).toFixed(2) + "R";
}

function maxDrawdown(trades: TradeOrder[]): string {
  const closed = trades.filter((t) => t.pnl_r !== null).sort((a, b) => (a.opened_at ?? "").localeCompare(b.opened_at ?? ""));
  let peak = 0, equity = 0, maxDD = 0;
  for (const t of closed) {
    equity += t.pnl_r ?? 0;
    if (equity > peak) peak = equity;
    const dd = peak - equity;
    if (dd > maxDD) maxDD = dd;
  }
  return maxDD === 0 ? "0R" : `-${maxDD.toFixed(2)}R`;
}

const DASHBOARD_TIME_ZONE = "Asia/Ho_Chi_Minh";
const VN_DATE_FORMATTER = new Intl.DateTimeFormat("en", {
  timeZone: DASHBOARD_TIME_ZONE,
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
});
const VN_TIME_FORMATTER = new Intl.DateTimeFormat("en", {
  timeZone: DASHBOARD_TIME_ZONE,
  hour: "2-digit",
  minute: "2-digit",
  hour12: false,
});

function vietnamDateKey(value: string | Date | null): string | null {
  if (!value) return null;
  const date = typeof value === "string" ? new Date(value) : value;
  if (Number.isNaN(date.getTime())) return null;

  const parts = VN_DATE_FORMATTER.formatToParts(date).reduce(
    (acc, part) => {
      if (part.type === "year" || part.type === "month" || part.type === "day") acc[part.type] = part.value;
      return acc;
    },
    {} as Record<string, string>,
  );
  if (!parts.year || !parts.month || !parts.day) return null;
  return `${parts.year}-${parts.month}-${parts.day}`;
}

function currentVietnamMonthKey(): string {
  return vietnamDateKey(new Date())?.slice(0, 7) ?? new Date().toISOString().slice(0, 7);
}

function shiftMonthKey(monthKey: string, delta: number): string {
  const [year, month] = monthKey.split("-").map(Number);
  return new Date(Date.UTC(year, month - 1 + delta, 1)).toISOString().slice(0, 7);
}

function monthLabel(monthKey: string): string {
  const [year, month] = monthKey.split("-").map(Number);
  return new Date(Date.UTC(year, month - 1, 1)).toLocaleString("en", {
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  });
}

function daysInMonth(monthKey: string): number {
  const [year, month] = monthKey.split("-").map(Number);
  return new Date(Date.UTC(year, month, 0)).getUTCDate();
}

function calendarDayIndex(monthKey: string, day: number): number {
  const [year, month] = monthKey.split("-").map(Number);
  return new Date(Date.UTC(year, month - 1, day)).getUTCDay();
}

function formatR(value: number): string {
  return `${value >= 0 ? "+" : ""}${value.toFixed(2)}R`;
}

function formatVietnamTime(value: string | null): string {
  if (!value) return "--";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "--";
  return VN_TIME_FORMATTER.format(date);
}

function hasPartialTakeProfit(t: TradeOrder): boolean {
  const plan = t.metadata?.partial_take_profit;
  return plan?.done === true && Number(plan.fraction) > 0;
}

function hasBreakevenApplied(t: TradeOrder): boolean {
  return t.metadata?.partial_take_profit?.breakeven_applied === true;
}

interface DailyPnlStats {
  key: string;
  trades: TradeOrder[];
  totalR: number;
  wins: number;
  losses: number;
  winRate: number;
  partialCount: number;
  breakevenCount: number;
}

function buildDailyPnlStats(trades: TradeOrder[], monthKey: string): Map<string, DailyPnlStats> {
  const buckets = new Map<string, TradeOrder[]>();
  for (const trade of trades) {
    if (trade.pnl_r === null) continue;
    const key = vietnamDateKey(trade.closed_at ?? trade.opened_at);
    if (!key || !key.startsWith(monthKey)) continue;
    const bucket = buckets.get(key) ?? [];
    bucket.push(trade);
    buckets.set(key, bucket);
  }

  const stats = new Map<string, DailyPnlStats>();
  for (const [key, dayTrades] of buckets) {
    const sorted = [...dayTrades].sort((a, b) => (a.closed_at ?? a.opened_at ?? "").localeCompare(b.closed_at ?? b.opened_at ?? ""));
    const total = totalR(sorted);
    const wins = sorted.filter((t) => (t.pnl_r ?? 0) > 0).length;
    const losses = sorted.filter((t) => (t.pnl_r ?? 0) < 0).length;
    stats.set(key, {
      key,
      trades: sorted,
      totalR: total,
      wins,
      losses,
      winRate: sorted.length ? Math.round((wins / sorted.length) * 100) : 0,
      partialCount: sorted.filter(hasPartialTakeProfit).length,
      breakevenCount: sorted.filter(hasBreakevenApplied).length,
    });
  }
  return stats;
}

// ---------------------------------------------------------------------------
// Sub-components
// ---------------------------------------------------------------------------

function StatCard({ label, value, sub, color }: { label: string; value: string; sub?: string; color?: string }) {
  return (
    <div className="min-w-0 rounded-lg border border-ink-700 bg-ink-900 p-3 sm:p-4">
      <div className="mb-1 text-xs text-slate-500">{label}</div>
      <div className={`break-words text-xl font-bold tabular-nums sm:text-2xl ${color ?? "text-slate-100"}`}>{value}</div>
      {sub && <div className="mt-0.5 text-xs text-slate-600">{sub}</div>}
    </div>
  );
}

function EquityCurve({ trades }: { trades: TradeOrder[] }) {
  const closed = [...trades]
    .filter((t) => t.pnl_r !== null && t.opened_at)
    .sort((a, b) => (a.opened_at ?? "").localeCompare(b.opened_at ?? ""));

  if (closed.length < 2) return <div className="flex h-32 items-center justify-center text-sm text-slate-600">Not enough data</div>;

  let equity = 0;
  const points: number[] = [0];
  for (const t of closed) {
    equity += t.pnl_r ?? 0;
    points.push(equity);
  }

  const min = Math.min(...points);
  const max = Math.max(...points);
  const range = max - min || 1;
  const w = 600, h = 120, pad = 8;

  const coords = points.map((v, i) => {
    const x = pad + (i / (points.length - 1)) * (w - pad * 2);
    const y = h - pad - ((v - min) / range) * (h - pad * 2);
    return `${x},${y}`;
  });

  const lastVal = points[points.length - 1];
  const lineColor = lastVal >= 0 ? "#4ade80" : "#f87171";

  return (
    <svg viewBox={`0 0 ${w} ${h}`} className="h-32 w-full" preserveAspectRatio="none">
      {/* Zero line */}
      {min < 0 && max > 0 && (
        <line
          x1={pad} x2={w - pad}
          y1={h - pad - ((0 - min) / range) * (h - pad * 2)}
          y2={h - pad - ((0 - min) / range) * (h - pad * 2)}
          stroke="#334155" strokeWidth="1" strokeDasharray="4,4"
        />
      )}
      <polyline points={coords.join(" ")} fill="none" stroke={lineColor} strokeWidth="1.5" />
      {/* Fill under curve */}
      <polygon
        points={`${pad},${h - pad} ${coords.join(" ")} ${w - pad},${h - pad}`}
        fill={lineColor} fillOpacity="0.08"
      />
    </svg>
  );
}

// ---------------------------------------------------------------------------
// PnL Bar Chart
// ---------------------------------------------------------------------------

type PeriodMode = "week" | "month" | "year";

/** Get Monday of the ISO week containing `date` (UTC) */
function weekMonday(date: Date): Date {
  const d = new Date(Date.UTC(date.getUTCFullYear(), date.getUTCMonth(), date.getUTCDate()));
  const dow = (d.getUTCDay() + 6) % 7; // Mon=0
  d.setUTCDate(d.getUTCDate() - dow);
  return d;
}

function addDays(d: Date, n: number): Date {
  return new Date(d.getTime() + n * 86400000);
}

function isoDate(d: Date): string {
  return d.toISOString().slice(0, 10);
}

/** Build the fixed set of slots + labels for each mode */
function buildSlots(mode: PeriodMode, anchor: Date, trades: TradeOrder[]): {
  slots: { key: string; label: string }[];
  nav: boolean;
} {
  if (mode === "week") {
    const mon = weekMonday(anchor);
    const DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri"];
    const slots = Array.from({ length: 5 }, (_, i) => {
      const d = addDays(mon, i);
      const key = isoDate(d);
      const label = `${DAY_NAMES[i]} ${d.getUTCDate()}`;
      return { key, label };
    });
    return { slots, nav: true };
  }

  if (mode === "month") {
    const y = anchor.getUTCFullYear();
    const MONTHS = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];
    const slots = MONTHS.map((label, i) => ({ key: `${y}-${String(i + 1).padStart(2, "0")}`, label }));
    return { slots, nav: true };
  }

  // year — dynamic: all years in data
  const years = [...new Set(
    trades
      .filter((t) => t.opened_at)
      .map((t) => String(new Date(t.opened_at!).getUTCFullYear()))
  )].sort();
  if (years.length === 0) years.push(String(anchor.getUTCFullYear()));
  const slots = years.map((y) => ({ key: y, label: y }));
  return { slots, nav: false };
}

/** Map each trade to a slot key */
function tradeSlotKey(t: TradeOrder, mode: PeriodMode): string {
  const d = new Date(t.opened_at!);
  if (mode === "week") return isoDate(d);
  if (mode === "month") {
    const y = d.getUTCFullYear();
    const m = String(d.getUTCMonth() + 1).padStart(2, "0");
    return `${y}-${m}`;
  }
  return String(d.getUTCFullYear());
}

function PnlBarChart({ trades }: { trades: TradeOrder[] }) {
  const [mode, setMode] = useState<PeriodMode>("month");
  const [anchor, setAnchor] = useState<Date>(() => new Date());

  const closed = trades.filter((t) => t.pnl_r !== null && t.opened_at);
  const { slots, nav } = buildSlots(mode, anchor, closed);

  // Aggregate per slot
  const buckets: Record<string, { profit: number; loss: number }> = {};
  for (const { key } of slots) buckets[key] = { profit: 0, loss: 0 };
  for (const t of closed) {
    const key = tradeSlotKey(t, mode);
    if (buckets[key]) {
      const r = t.pnl_r ?? 0;
      if (r >= 0) buckets[key].profit += r;
      else buckets[key].loss += r;
    }
  }

  const totalProfit = Object.values(buckets).reduce((s, b) => s + b.profit, 0);
  const totalLoss = Object.values(buckets).reduce((s, b) => s + b.loss, 0);
  const net = totalProfit + totalLoss;

  // SVG
  const W = 600, H = 160, padX = 8, padY = 12, labelH = 22;
  const chartH = H - padY - labelH;
  const maxAbsSlot = Math.max(...slots.map((s) => Math.max(buckets[s.key].profit, Math.abs(buckets[s.key].loss))), 0.01);
  const slotW = (W - padX * 2) / slots.length;
  const barW = Math.max(4, slotW * 0.55);
  const zeroY = padY + chartH / 2;
  const half = chartH / 2;

  // Nav helpers
  const prev = () => {
    if (mode === "week") setAnchor((a) => addDays(weekMonday(a), -7));
    else if (mode === "month") setAnchor((a) => new Date(Date.UTC(a.getUTCFullYear() - 1, 0, 1)));
  };
  const next = () => {
    if (mode === "week") setAnchor((a) => addDays(weekMonday(a), 7));
    else if (mode === "month") setAnchor((a) => new Date(Date.UTC(a.getUTCFullYear() + 1, 0, 1)));
  };

  // Nav label
  const navLabel = mode === "week"
    ? (() => { const m = weekMonday(anchor); return `Week of ${m.toLocaleString("en", { month: "short", day: "numeric", timeZone: "UTC" })}`; })()
    : mode === "month" ? String(anchor.getUTCFullYear())
    : "";

  return (
    <div>
      {/* Header row */}
      <div className="mb-3 flex flex-col items-start justify-between gap-3 sm:flex-row sm:gap-2">
        <div>
          <div className="text-xs text-slate-500">Profit / Loss (R)</div>
          <div className={`text-xl font-bold ${net >= 0 ? "text-green-400" : "text-red-400"}`}>
            {net >= 0 ? "+" : ""}{net.toFixed(2)}R
          </div>
        </div>
        <div className="flex w-full flex-col items-start gap-1.5 sm:w-auto sm:items-end">
          {/* Mode toggle */}
          <div className="flex rounded-lg border border-ink-700 p-0.5">
            {(["week", "month", "year"] as PeriodMode[]).map((p) => (
              <button
                key={p}
                onClick={() => { setMode(p); setAnchor(new Date()); }}
                className={[
                  "rounded px-2.5 py-0.5 text-xs capitalize transition-colors",
                  mode === p ? "bg-blue-600 text-white" : "text-slate-500 hover:text-slate-300",
                ].join(" ")}
              >
                {p.charAt(0).toUpperCase() + p.slice(1)}
              </button>
            ))}
          </div>
          {/* Period nav */}
          {nav && (
            <div className="flex items-center gap-1">
              <button onClick={prev} className="rounded px-1.5 py-0.5 text-xs text-slate-500 hover:text-slate-300 border border-ink-700 hover:border-slate-500">‹</button>
              <span className="text-xs text-slate-400 min-w-[80px] text-center">{navLabel}</span>
              <button onClick={next} className="rounded px-1.5 py-0.5 text-xs text-slate-500 hover:text-slate-300 border border-ink-700 hover:border-slate-500">›</button>
            </div>
          )}
        </div>
      </div>

      {/* SVG bars */}
      <svg viewBox={`0 0 ${W} ${H}`} className="h-44 w-full" preserveAspectRatio="none">
        {/* Zero line */}
        <line x1={padX} x2={W - padX} y1={zeroY} y2={zeroY} stroke="#334155" strokeWidth="1" />

        {slots.map(({ key, label }, i) => {
          const { profit, loss } = buckets[key];
          const cx = padX + i * slotW + slotW / 2;
          const profitH = (profit / maxAbsSlot) * half;
          const lossH = (Math.abs(loss) / maxAbsSlot) * half;

          return (
            <g key={key}>
              {profit > 0 && (
                <rect x={cx - barW / 2} y={zeroY - profitH} width={barW} height={profitH} fill="#4ade80" fillOpacity="0.85" rx="1.5" />
              )}
              {loss < 0 && (
                <rect x={cx - barW / 2} y={zeroY} width={barW} height={lossH} fill="#f87171" fillOpacity="0.85" rx="1.5" />
              )}
              {/* Empty slot indicator */}
              {profit === 0 && loss === 0 && (
                <rect x={cx - 1} y={zeroY - 2} width={2} height={4} fill="#334155" />
              )}
              <text x={cx} y={H - 4} textAnchor="middle" fontSize="8" fill="#475569">{label}</text>
            </g>
          );
        })}
      </svg>

      {/* Legend */}
      <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-xs text-slate-500">
        <span><span className="mr-1 inline-block h-2 w-2 rounded-sm bg-green-400" />Profit +{totalProfit.toFixed(2)}R</span>
        <span><span className="mr-1 inline-block h-2 w-2 rounded-sm bg-red-400" />Loss {totalLoss.toFixed(2)}R</span>
      </div>
    </div>
  );
}

function DailyPnlCalendar({ trades }: { trades: TradeOrder[] }) {
  const [monthKey, setMonthKey] = useState<string>(() => currentVietnamMonthKey());
  const [selectedDay, setSelectedDay] = useState<string | null>(null);

  const dailyStats = buildDailyPnlStats(trades, monthKey);
  const monthStats = [...dailyStats.values()];
  const monthTotal = monthStats.reduce((sum, day) => sum + day.totalR, 0);
  const monthTrades = monthStats.reduce((sum, day) => sum + day.trades.length, 0);
  const monthWins = monthStats.reduce((sum, day) => sum + day.wins, 0);
  const monthWinRate = monthTrades ? Math.round((monthWins / monthTrades) * 100) : 0;
  const effectiveSelectedDay = selectedDay?.startsWith(monthKey) ? selectedDay : null;
  const selectedStats = effectiveSelectedDay ? dailyStats.get(effectiveSelectedDay) : null;

  const cells: ({ type: "blank"; key: string } | { type: "day"; key: string; day: number })[] = [];
  let firstDaySeen = false;
  for (let day = 1; day <= daysInMonth(monthKey); day += 1) {
    const weekday = calendarDayIndex(monthKey, day);

    if (!firstDaySeen) {
      firstDaySeen = true;
      const mondayBased = (weekday + 6) % 7;
      for (let i = 0; i < mondayBased; i += 1) cells.push({ type: "blank", key: `blank-${i}` });
    }

    cells.push({ type: "day", key: `${monthKey}-${String(day).padStart(2, "0")}`, day });
  }

  return (
    <div className="mb-6 rounded-lg border border-ink-700 bg-ink-900 p-4">
      <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="text-xs font-semibold uppercase tracking-wider text-slate-500">Daily P&amp;L Calendar</div>
          <div className={`mt-1 text-2xl font-bold ${monthTotal >= 0 ? "text-green-400" : "text-red-400"}`}>
            {formatR(monthTotal)}
          </div>
          <div className="mt-0.5 text-xs text-slate-500">
            {monthTrades} closed trades · {monthTrades ? `${monthWinRate}% win rate` : "No closed trades"} · {DASHBOARD_TIME_ZONE}
          </div>
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={() => setMonthKey((value) => shiftMonthKey(value, -1))}
            className="rounded border border-ink-700 px-2 py-1 text-sm text-slate-400 transition-colors hover:border-slate-500 hover:text-slate-200"
            aria-label="Previous month"
          >
            ‹
          </button>
          <div className="min-w-[92px] text-center text-sm font-semibold text-slate-200">{monthLabel(monthKey)}</div>
          <button
            onClick={() => setMonthKey((value) => shiftMonthKey(value, 1))}
            className="rounded border border-ink-700 px-2 py-1 text-sm text-slate-400 transition-colors hover:border-slate-500 hover:text-slate-200"
            aria-label="Next month"
          >
            ›
          </button>
        </div>
      </div>

      <div className="grid grid-cols-7 gap-1 text-center text-[9px] font-semibold uppercase tracking-normal text-slate-600 sm:gap-2 sm:text-[11px] sm:tracking-wider">
        {["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((day) => (
          <div key={day} className="rounded-md bg-ink-950 py-1.5 sm:py-2">{day}</div>
        ))}
      </div>

      <div className="mt-1 grid grid-cols-7 gap-1 sm:mt-2 sm:gap-2">
        {cells.map((cell) => {
          if (cell.type === "blank") return <div key={cell.key} className="min-h-[68px] sm:min-h-[104px]" />;

          const stats = dailyStats.get(cell.key);
          const isSelected = effectiveSelectedDay === cell.key;
          const tone = !stats
            ? "border-ink-800 bg-ink-950/80 text-slate-500"
            : stats.totalR > 0
              ? "border-green-500/35 bg-green-500/10 text-green-300"
              : stats.totalR < 0
                ? "border-red-500/35 bg-red-500/10 text-red-300"
                : "border-slate-600/35 bg-slate-500/10 text-slate-300";

          return (
            <button
              key={cell.key}
              onClick={() => setSelectedDay(cell.key)}
              className={[
                "min-h-[68px] min-w-0 rounded-md border p-1.5 text-left transition-colors hover:border-cyan-400/60 sm:min-h-[104px] sm:rounded-lg sm:p-3",
                "focus:outline-none focus:ring-1 focus:ring-cyan-300",
                tone,
                isSelected ? "border-cyan-300/80 ring-1 ring-cyan-300" : "",
              ].join(" ")}
            >
              <div className="flex items-start justify-between gap-1 sm:gap-2">
                <div className="text-sm font-bold text-slate-100 sm:text-lg">{cell.day}</div>
                {stats && <div className="hidden text-[11px] text-slate-500 sm:block">{stats.trades.length}T</div>}
              </div>
              <div className={`mt-2 whitespace-nowrap text-[9px] font-bold leading-none tracking-[-0.02em] tabular-nums sm:mt-3 sm:text-[11px] lg:text-base ${stats ? "" : "text-slate-700"}`}>
                {stats ? formatR(stats.totalR) : "--"}
              </div>
              <div className="mt-1 hidden text-xs text-slate-500 sm:block">
                {stats ? `${stats.winRate}% win · ${stats.wins}W/${stats.losses}L` : "No trades"}
              </div>
            </button>
          );
        })}
      </div>

      <div className="mt-4 rounded-lg border border-ink-700 bg-ink-950">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-ink-700 px-4 py-3">
          <div>
            <div className="text-xs text-slate-500">Selected day</div>
            <div className="text-sm font-semibold text-slate-200">{effectiveSelectedDay ?? "Pick a day"}</div>
          </div>
          <div className="flex flex-wrap gap-4 text-xs">
            <span className="text-slate-500">Total <span className={selectedStats && selectedStats.totalR < 0 ? "font-semibold text-red-400" : "font-semibold text-green-400"}>{selectedStats ? formatR(selectedStats.totalR) : "--"}</span></span>
            <span className="text-slate-500">W/L <span className="font-semibold text-slate-300">{selectedStats ? `${selectedStats.wins}/${selectedStats.losses}` : "--"}</span></span>
            <span className="text-slate-500">Partial <span className="font-semibold text-slate-300">{selectedStats?.partialCount ?? 0}</span></span>
            <span className="text-slate-500">BE <span className="font-semibold text-slate-300">{selectedStats?.breakevenCount ?? 0}</span></span>
          </div>
        </div>

        {!selectedStats ? (
          <div className="px-4 py-5 text-sm text-slate-600">No closed trades for this day.</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="min-w-[560px] w-full text-xs">
              <thead>
                <tr className="border-b border-ink-700">
                  <th className="px-4 py-2 text-left font-normal text-slate-500">Time</th>
                  <th className="px-4 py-2 text-left font-normal text-slate-500">Direction</th>
                  <th className="px-4 py-2 text-left font-normal text-slate-500">Playbook</th>
                  <th className="px-4 py-2 text-right font-normal text-slate-500">R</th>
                  <th className="px-4 py-2 text-right font-normal text-slate-500">Partial / BE</th>
                </tr>
              </thead>
              <tbody>
                {selectedStats.trades.map((trade) => {
                  const r = trade.pnl_r ?? 0;
                  const partial = hasPartialTakeProfit(trade);
                  const breakeven = hasBreakevenApplied(trade);
                  return (
                    <tr key={trade.id} className="border-b border-ink-700/50 last:border-0">
                      <td className="px-4 py-2 text-slate-400">{formatVietnamTime(trade.closed_at ?? trade.opened_at)}</td>
                      <td className="px-4 py-2 text-slate-300">{trade.direction ?? trade.side}</td>
                      <td className="px-4 py-2 text-slate-400">{displayPlaybook(trade.playbook ?? "unknown")}</td>
                      <td className={`px-4 py-2 text-right font-semibold ${r >= 0 ? "text-green-400" : "text-red-400"}`}>{formatR(r)}</td>
                      <td className="px-4 py-2 text-right text-slate-400">
                        {partial || breakeven ? `${partial ? "Partial" : ""}${partial && breakeven ? " / " : ""}${breakeven ? "BE" : ""}` : "--"}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}

function BreakdownTable({ title, groups }: { title: string; groups: Record<string, TradeOrder[]> }) {
  const rows = Object.entries(groups)
    .map(([key, trades]) => ({
      key,
      count: trades.filter((t) => t.pnl_r !== null).length,
      r: totalR(trades),
      wr: winRate(trades),
    }))
    .sort((a, b) => b.r - a.r);

  return (
    <div>
      <div className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-500">{title}</div>
      <div className="overflow-x-auto rounded-lg border border-ink-700">
        <table className="min-w-[340px] w-full text-xs">
          <thead>
            <tr className="border-b border-ink-700 bg-ink-900">
              <th className="px-3 py-2 text-left text-slate-500 font-normal">{title}</th>
              <th className="px-3 py-2 text-right text-slate-500 font-normal">Trades</th>
              <th className="px-3 py-2 text-right text-slate-500 font-normal">Win%</th>
              <th className="px-3 py-2 text-right text-slate-500 font-normal">Total R</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.key} className="border-b border-ink-700/50 bg-ink-950 last:border-0">
                <td className="px-3 py-2 text-slate-300">{row.key}</td>
                <td className="px-3 py-2 text-right text-slate-400">{row.count}</td>
                <td className="px-3 py-2 text-right text-slate-400">{row.wr}</td>
                <td className={`px-3 py-2 text-right font-semibold ${row.r >= 0 ? "text-green-400" : "text-red-400"}`}>
                  {row.r >= 0 ? "+" : ""}{row.r.toFixed(2)}R
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Account Balance Bar (MT5 live data)
// ---------------------------------------------------------------------------

interface AccountSnapshot {
  label: string;
  broker: string | null;
  login: number | null;
  server: string | null;
  balance: number;
  equity: number;
  margin: number;
  free_margin: number;
  profit: number;
  currency: string;
  snapshot_at: string;
  dashboard_archived?: boolean;
  daily: {
    trading_day: string | null;
    timezone: string | null;
    balance_at_midnight: number | null;
    profit: number | null;
    profit_pct: number | null;
    initial_balance: number | null;
    baseline_source: string | null;
    bot_daily_loss_limit_pct?: number | null;
  };
  execution: {
    requested_enabled: boolean;
    effective_enabled: boolean;
    hard_enabled: boolean;
    worker_status: string;
    open_bot_positions: number;
    pending_bot_orders: number;
    heartbeat_at: string | null;
  };
  manual_trading_lock: {
    requested_enabled: boolean;
    effective_enabled: boolean;
    baseline_position_count: number;
    baseline_order_count: number;
    requested_at: string | null;
    acknowledged_at: string | null;
    last_action_at: string | null;
    last_error: string | null;
  };
}

async function fetchAccounts(): Promise<AccountSnapshot[]> {
  const res = await authFetch("/api/accounts");
  if (!res.ok) return [];
  const data: { accounts: AccountSnapshot[] } = await res.json();
  return data.accounts ?? [];
}

function staleness(snapshotAt: string): { stale: boolean; label: string } {
  const ageMs = Date.now() - new Date(snapshotAt).getTime();
  const ageSec = Math.floor(ageMs / 1000);
  if (ageSec < 120) return { stale: false, label: `${ageSec}s ago` };
  if (ageSec < 3600) return { stale: true, label: `${Math.floor(ageSec / 60)}m ago` };
  return { stale: true, label: `${Math.floor(ageSec / 3600)}h ago` };
}

async function updateExecution(label: string, enabled: boolean): Promise<void> {
  const res = await authFetch(`/api/accounts/${encodeURIComponent(label)}/execution`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ enabled }),
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail ?? "Could not update bot execution");
  }
}

async function updateDashboardArchive(label: string, archived: boolean): Promise<void> {
  const res = await authFetch(`/api/accounts/${encodeURIComponent(label)}/dashboard`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ archived }),
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail ?? "Could not update account archive");
  }
}

async function closeAllPositions(label: string, includeManualPositions: boolean): Promise<void> {
  const res = await authFetch(`/api/accounts/${encodeURIComponent(label)}/close-all`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      reason: "Account Dashboard emergency close",
      include_manual_positions: includeManualPositions,
    }),
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail ?? "Could not queue close-all command");
  }
}

function AccountCard({ acc, archiveBusy, onArchive }: { acc: AccountSnapshot; archiveBusy: boolean; onArchive: () => void }) {
  const drawdownPct = acc.balance > 0 ? Math.max(0, (acc.balance - acc.equity) / acc.balance * 100) : 0;
  const { stale, label: staleLabel } = staleness(acc.execution.heartbeat_at ?? acc.snapshot_at);
  const offline = stale || acc.execution.worker_status !== "online";
  const cur = acc.currency;
  const queryClient = useQueryClient();
  const [confirmClose, setConfirmClose] = useState(false);
  const [includeManualPositions, setIncludeManualPositions] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const dailyProfit = acc.daily?.profit ?? 0;
  const dailyProfitPct = acc.daily?.profit_pct ?? 0;
  const dailyLossUsedPct = Math.max(0, -dailyProfitPct);
  const dailyLossLimitPct = acc.daily?.bot_daily_loss_limit_pct ?? 0;
  const dailyLossUsage = dailyLossLimitPct > 0 ? dailyLossUsedPct / dailyLossLimitPct : 0;
  const toggleMutation = useMutation({
    mutationFn: (enabled: boolean) => updateExecution(acc.label, enabled),
    onSuccess: () => {
      setActionError(null);
      void queryClient.invalidateQueries({ queryKey: ["accounts"] });
    },
    onError: (error: Error) => setActionError(error.message),
  });
  const closeMutation = useMutation({
    mutationFn: () => closeAllPositions(acc.label, includeManualPositions),
    onSuccess: () => {
      setConfirmClose(false);
      setIncludeManualPositions(false);
      setActionError(null);
      void queryClient.invalidateQueries({ queryKey: ["accounts"] });
    },
    onError: (error: Error) => setActionError(error.message),
  });

  return (
    <div className={`min-w-0 rounded-lg border bg-ink-900 p-3 sm:p-4 ${offline ? "border-yellow-600/40" : "border-ink-700"}`}>
      {/* Header */}
      <div className="mb-3 flex items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="truncate text-sm font-semibold text-slate-100">{acc.label}</div>
          <div className="truncate text-xs text-slate-500">
            {acc.login} · {acc.server ?? acc.broker ?? "MT5"}
          </div>
        </div>
        <div className="flex shrink-0 flex-col items-end gap-2">
          <div className="flex items-center gap-2">
            <span className={`text-xs ${offline ? "text-yellow-400" : "text-green-400"}`}>
              {acc.execution.worker_status === "retired" ? "Retired" : offline ? "Offline" : staleLabel}
            </span>
            <details className="relative" onKeyDown={(event) => {
              if (event.key === "Escape") {
                event.currentTarget.open = false;
                event.currentTarget.querySelector("summary")?.focus();
              }
            }}>
              <summary aria-label={`Actions for ${acc.label}`} className="grid h-11 w-11 cursor-pointer list-none place-items-center rounded border border-ink-700 text-slate-300 hover:bg-ink-700 [&::-webkit-details-marker]:hidden">
                <Ellipsis size={16} aria-hidden="true" />
              </summary>
              <button type="button" disabled={archiveBusy} onClick={onArchive}
                className="absolute right-0 z-10 mt-1 min-h-11 whitespace-nowrap rounded border border-ink-700 bg-ink-950 px-3 text-xs text-slate-100 shadow-lg hover:bg-ink-700 disabled:opacity-50">
                Archive account
              </button>
            </details>
          </div>
          <button
            type="button"
            role="switch"
            aria-checked={acc.execution.effective_enabled}
            aria-label={`Bot execution for ${acc.label}`}
            disabled={toggleMutation.isPending || (!acc.execution.hard_enabled && !acc.execution.requested_enabled)}
            onClick={() => toggleMutation.mutate(!acc.execution.requested_enabled)}
            className={`flex items-center gap-2 rounded-full border px-2.5 py-1 text-[11px] font-semibold transition ${acc.execution.effective_enabled ? "border-cyan-400/50 bg-cyan-400/10 text-cyan-300" : "border-ink-600 bg-ink-950 text-slate-500"} disabled:cursor-not-allowed disabled:opacity-50`}
          >
            <span className={`relative h-4 w-7 rounded-full ${acc.execution.effective_enabled ? "bg-cyan-500" : "bg-ink-600"}`}>
              <span className={`absolute top-0.5 h-3 w-3 rounded-full bg-white transition-all ${acc.execution.effective_enabled ? "left-3.5" : "left-0.5"}`} />
            </span>
            Bot {acc.execution.effective_enabled ? "ON" : "OFF"}
          </button>
          <div
            role="status"
            aria-label={`Manual trading lock status for ${acc.label}`}
            className={`flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-semibold ${
              acc.manual_trading_lock.effective_enabled
                ? "border-red-400/60 bg-red-500/15 text-red-200"
                : acc.manual_trading_lock.requested_enabled
                  ? "border-yellow-400/50 bg-yellow-500/10 text-yellow-200"
                  : "border-ink-600 bg-ink-950 text-slate-500"
            }`}
          >
            <span aria-hidden="true">{acc.manual_trading_lock.effective_enabled ? "🔒" : "●"}</span>
            {acc.manual_trading_lock.effective_enabled
              ? "Manual LOCKED"
              : acc.manual_trading_lock.requested_enabled
                ? "Lock arming"
                : "Manual guard inactive"}
          </div>
        </div>
      </div>

      {/* Metrics grid */}
      <div className="grid grid-cols-2 gap-x-3 gap-y-3 text-xs sm:grid-cols-4 sm:gap-x-4 sm:gap-y-2">
        <div className="min-w-0">
          <div className="text-slate-500">Balance</div>
          <div className="break-words font-semibold tabular-nums text-slate-100">{acc.balance.toLocaleString("en", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} {cur}</div>
        </div>
        <div className="min-w-0">
          <div className="text-slate-500">Equity</div>
          <div className={`break-words font-semibold tabular-nums ${acc.equity >= acc.balance ? "text-green-400" : "text-red-400"}`}>
            {acc.equity.toLocaleString("en", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} {cur}
          </div>
        </div>
        <div className="min-w-0">
          <div className="text-slate-500">Open PnL</div>
          <div className={`break-words font-semibold tabular-nums ${acc.profit >= 0 ? "text-green-400" : "text-red-400"}`}>
            {acc.profit >= 0 ? "+" : ""}{acc.profit.toLocaleString("en", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} {cur}
          </div>
        </div>
        <div className="min-w-0">
          <div className="text-slate-500">Today Profit · CE(S)T</div>
          <div className={`break-words font-semibold tabular-nums ${dailyProfit >= 0 ? "text-green-400" : "text-red-400"}`}>
            {dailyProfit >= 0 ? "+" : ""}{dailyProfit.toLocaleString("en", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} {cur}
            <span className="ml-1.5 text-[11px] opacity-80">({dailyProfitPct >= 0 ? "+" : ""}{dailyProfitPct.toFixed(2)}%)</span>
          </div>
        </div>
      </div>

      {/* Progress bars */}
      <div className="mt-3 space-y-1.5">
        {/* Drawdown */}
        <div>
          <div className="mb-0.5 flex justify-between text-xs">
            <span className="text-slate-500">Drawdown</span>
            <span className={drawdownPct > 5 ? "text-red-400" : "text-slate-400"}>{drawdownPct.toFixed(2)}%</span>
          </div>
          <div className="h-1 w-full rounded-full bg-ink-700">
            <div
              className={`h-1 rounded-full transition-all ${drawdownPct > 10 ? "bg-red-500" : drawdownPct > 5 ? "bg-yellow-500" : "bg-green-500"}`}
              style={{ width: `${Math.min(drawdownPct, 100)}%` }}
            />
          </div>
        </div>
        {dailyLossLimitPct > 0 && acc.daily?.profit_pct != null ? <div>
          <div className="mb-0.5 flex justify-between text-xs">
            <span className="text-slate-500">Bot daily loss used</span>
            <span className={dailyLossUsage >= 0.8 ? "text-red-400" : "text-slate-400"}>{dailyLossUsedPct.toFixed(2)}% / {dailyLossLimitPct.toFixed(2)}%</span>
          </div>
          <div className="h-1 w-full rounded-full bg-ink-700">
            <div
              className={`h-1 rounded-full transition-all ${dailyLossUsage >= 0.8 ? "bg-red-500" : dailyLossUsage >= 0.6 ? "bg-yellow-500" : "bg-cyan-500"}`}
              style={{ width: `${Math.min(dailyLossUsage * 100, 100)}%` }}
            />
          </div>
        </div> : null}
      </div>

      <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-ink-700/70 pt-3">
        <div className="text-[11px] text-slate-500">
          Bot: {acc.execution.open_bot_positions} position · {acc.execution.pending_bot_orders} pending
          {acc.daily?.initial_balance == null ? " · % uses midnight balance until ACCOUNT_INITIAL_BALANCE is set" : ""}
        </div>
        <button
          type="button"
          onClick={() => {
            setIncludeManualPositions(false);
            setConfirmClose(true);
          }}
          className="rounded-md border border-red-500/40 bg-red-500/10 px-3 py-1.5 text-xs font-semibold text-red-300 hover:bg-red-500/20"
        >
          Close all position
        </button>
      </div>
      {actionError ? <div className="mt-2 rounded border border-red-500/30 bg-red-500/10 px-2 py-1.5 text-xs text-red-300">{actionError}</div> : null}
      {acc.manual_trading_lock.last_error ? (
        <div className="mt-2 rounded border border-red-500/30 bg-red-500/10 px-2 py-1.5 text-xs text-red-300">
          Manual lock error: {acc.manual_trading_lock.last_error}
        </div>
      ) : null}

      {confirmClose ? (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
          <div className="w-full max-w-md rounded-xl border border-red-500/30 bg-ink-900 p-5 shadow-2xl">
            <h2 className="text-base font-semibold text-slate-100">Close all position?</h2>
            <p className="mt-2 text-sm leading-relaxed text-slate-400">
              {acc.execution.open_bot_positions} bot position(s) will be closed and {acc.execution.pending_bot_orders} pending bot order(s) will be cancelled. Bot execution will remain {acc.execution.requested_enabled ? "ON" : "OFF"}.
            </p>
            <label className="mt-4 flex cursor-pointer items-start gap-3 rounded-lg border border-red-500/25 bg-red-500/5 p-3">
              <input
                type="checkbox"
                checked={includeManualPositions}
                onChange={(event) => setIncludeManualPositions(event.target.checked)}
                className="mt-0.5 h-4 w-4 rounded border-ink-600 accent-red-500"
              />
              <span>
                <span className="block text-sm font-semibold text-red-200">Close human positions too</span>
                <span className="mt-0.5 block text-xs leading-relaxed text-slate-500">
                  Include every manual/human position for this symbol. Manual pending orders remain untouched.
                </span>
              </span>
            </label>
            <div className="mt-5 flex justify-end gap-2">
              <button type="button" onClick={() => { setConfirmClose(false); setIncludeManualPositions(false); }} className="rounded-md border border-ink-600 px-3 py-2 text-sm text-slate-300">Cancel</button>
              <button type="button" disabled={closeMutation.isPending} onClick={() => closeMutation.mutate()} className="rounded-md bg-red-600 px-3 py-2 text-sm font-semibold text-white disabled:opacity-50">
                {closeMutation.isPending ? "Queuing..." : includeManualPositions ? "Close all positions" : "Close bot positions"}
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}

function AccountBalanceBar({ accounts, active, isLoading }: { accounts: AccountSnapshot[]; active: AccountSnapshot[]; isLoading: boolean }) {
  const queryClient = useQueryClient();
  const openAccountJournal = useNavigationStore((state) => state.openAccountJournal);
  const archiveMutation = useMutation({
    mutationFn: ({ label, archived }: { label: string; archived: boolean }) => updateDashboardArchive(label, archived),
    onSuccess: async (_result, { label, archived }) => {
      await queryClient.cancelQueries({ queryKey: ["accounts"] });
      queryClient.setQueryData<AccountSnapshot[]>(["accounts"], (current) =>
        current?.map((account) => account.label === label ? { ...account, dashboard_archived: archived } : account),
      );
      await queryClient.invalidateQueries({ queryKey: ["accounts"] });
    },
  });
  if (isLoading) return null;
  if (accounts.length === 0) {
    return (
      <div className="mb-6 rounded-lg border border-ink-700 bg-ink-900 px-4 py-3 text-xs text-slate-600">
        No MT5 account data yet — worker will populate this on the next cycle.
      </div>
    );
  }

  const archived = accounts.filter((account) => account.dashboard_archived);
  return (
    <section className="mb-6 space-y-3" aria-label="Trading accounts">
      <h2 className="text-xs font-semibold text-slate-400">Active accounts</h2>
      {active.length ? (
        <div className={`grid gap-3 ${active.length > 1 ? "md:grid-cols-2" : ""}`}>
          {active.map((acc) => <AccountCard key={acc.label} acc={acc} archiveBusy={archiveMutation.isPending}
            onArchive={() => archiveMutation.mutate({ label: acc.label, archived: true })} />)}
        </div>
      ) : <p className="text-sm text-slate-400">Unarchive an account to show its dashboard card.</p>}
      {archiveMutation.isError ? <p role="alert" className="text-xs text-red-300">{archiveMutation.error.message}</p> : null}
      {archived.length ? (
        <details className="rounded-lg border border-ink-700 bg-ink-900">
          <summary className="min-h-11 cursor-pointer px-3 py-3 text-sm font-medium text-slate-200">
            Archived accounts ({archived.length})
          </summary>
          <ul className="divide-y divide-ink-700 border-t border-ink-700">
            {archived.map((account) => (
              <li key={account.label} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2">
                <div className="min-w-0">
                  <div className="text-sm font-medium text-slate-100">{account.label}</div>
                  <div className="text-xs text-slate-400">
                    Last balance {account.balance.toLocaleString("en", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} {account.currency}
                    {" · "}Updated {formatVietnamTime(account.snapshot_at)}
                  </div>
                </div>
                <div className="flex flex-wrap gap-2">
                  <button type="button" className="min-h-11 rounded border border-ink-700 px-3 text-xs text-cyan-200 hover:bg-ink-700"
                    onClick={() => openAccountJournal(account.label)}>View Journal</button>
                  <button type="button" disabled={archiveMutation.isPending} className="min-h-11 rounded border border-ink-700 px-3 text-xs text-slate-200 hover:bg-ink-700 disabled:opacity-50"
                    onClick={() => archiveMutation.mutate({ label: account.label, archived: false })}>Unarchive</button>
                </div>
              </li>
            ))}
          </ul>
        </details>
      ) : null}
    </section>
  );
}

function AccountPerformanceFilter({
  accounts,
  selected,
  onSelect,
}: {
  accounts: AccountSnapshot[];
  selected: string;
  onSelect: (value: string) => void;
}) {
  const options = [...accounts.map((account) => account.label), ALL_ACCOUNTS];
  if (accounts.length === 0) return null;
  return (
    <div className="mb-4 flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
      <div>
        <div className="text-xs font-semibold uppercase tracking-wider text-slate-500">Performance</div>
        <div className="text-sm font-semibold text-slate-100">
          {selected === ALL_ACCOUNTS ? "All active accounts" : selected}
        </div>
      </div>
      <div className="flex max-w-full flex-wrap gap-1 rounded-lg border border-ink-700 bg-ink-900 p-1 sm:justify-end">
        {options.map((value) => {
          const label = value === ALL_ACCOUNTS ? "All active accounts" : value;
          const active = selected === value;
          return (
            <button
              key={value}
              type="button"
              aria-pressed={active}
              onClick={() => onSelect(value)}
              className={`rounded-md px-3 py-1.5 text-xs font-semibold transition ${
                active
                  ? "bg-cyan-400/15 text-cyan-100"
                  : "text-slate-400 hover:bg-ink-800 hover:text-slate-100"
              }`}
            >
              {label}
            </button>
          );
        })}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Main page
// ---------------------------------------------------------------------------

export function AccountDashboardPage() {
  const { data: accounts = [], isLoading: accountsLoading } = useQuery({
    queryKey: ["accounts"],
    queryFn: fetchAccounts,
    refetchInterval: 30_000,
    staleTime: 25_000,
  });
  const [selectedAccount, setSelectedAccount] = useState(DEFAULT_ACCOUNT_LABEL);
  const activeAccounts = accounts.filter((account) => !account.dashboard_archived).sort(
    (left, right) => Number(right.label === DEFAULT_ACCOUNT_LABEL) - Number(left.label === DEFAULT_ACCOUNT_LABEL),
  );
  const activeLabels = activeAccounts.map((account) => account.label);
  const performanceSelection = selectedAccount === ALL_ACCOUNTS || activeLabels.includes(selectedAccount)
    ? selectedAccount
    : activeLabels[0] ?? ALL_ACCOUNTS;
  const performanceLabels = performanceSelection === ALL_ACCOUNTS ? activeLabels : [performanceSelection];
  useEffect(() => {
    if (activeAccounts.length > 0 && selectedAccount !== performanceSelection) setSelectedAccount(performanceSelection);
  }, [activeAccounts.length, performanceSelection, selectedAccount]);

  const { data: trades = [], isLoading, isError } = useQuery({
    queryKey: ["dashboard-trades", performanceLabels],
    queryFn: async () => (await Promise.all(performanceLabels.map(fetchAllTrades))).flat(),
    enabled: performanceLabels.length > 0,
    staleTime: 30_000,
  });

  const closed = trades.filter((t) => t.pnl_r !== null);
  const wins = closed.filter((t) => (t.pnl_r ?? 0) > 0);
  const total = totalR(closed);

  return (
    <div className="h-full min-w-0 overflow-y-auto bg-ink-950 p-3 pb-20 text-slate-100 sm:p-6 sm:pb-6">
      <h1 className="mb-4 text-lg font-semibold text-slate-100 sm:mb-6">Account Dashboard</h1>

      {/* MT5 live account balance */}
      <AccountBalanceBar accounts={accounts} active={activeAccounts} isLoading={accountsLoading} />
      <AccountPerformanceFilter accounts={activeAccounts} selected={performanceSelection} onSelect={setSelectedAccount} />
      {isLoading ? <p className="text-sm text-slate-400">Loading trades...</p>
        : isError ? <p role="alert" className="text-sm text-red-400">Failed to load trades.</p>
        : activeAccounts.length > 0 ? <>

      {/* Stats row */}
      <div className="mb-6 grid grid-cols-2 gap-2 sm:grid-cols-4 sm:gap-3 lg:grid-cols-6">
        <StatCard
          label="Total R"
          value={`${total >= 0 ? "+" : ""}${total.toFixed(2)}R`}
          sub={`${closed.length} closed trades`}
          color={total >= 0 ? "text-green-400" : "text-red-400"}
        />
        <StatCard label="Win Rate" value={winRate(closed)} sub={`${wins.length} wins`} color="text-blue-400" />
        <StatCard label="Expectancy" value={expectancy(closed)} color="text-slate-100" />
        <StatCard label="Max Drawdown" value={maxDrawdown(closed)} color="text-orange-400" />
        <StatCard label="Total Trades" value={String(trades.length)} sub={`${closed.length} closed`} />
        <StatCard
          label="Open"
          value={String(trades.length - closed.length)}
          color="text-yellow-400"
        />
      </div>

      {/* Charts row */}
      <div className="mb-6 grid gap-4 lg:grid-cols-2">
        <div className="rounded-lg border border-ink-700 bg-ink-900 p-4">
          <div className="mb-3 text-xs font-semibold uppercase tracking-wider text-slate-500">Equity Curve (R)</div>
          <EquityCurve trades={trades} />
        </div>
        <div className="rounded-lg border border-ink-700 bg-ink-900 p-4">
          <PnlBarChart trades={trades} />
        </div>
      </div>

      <DailyPnlCalendar trades={trades} />

      {/* Breakdowns */}
      <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
        <BreakdownTable title="Playbook" groups={groupBy(closed, (t) => displayPlaybook(t.playbook ?? "unknown"))} />
        <BreakdownTable title="Direction" groups={groupBy(closed, (t) => t.direction ?? t.side)} />
        <BreakdownTable title="Session" groups={groupBy(closed, (t) => {
          // prefer stored session field, fall back to deriving from opened_at
          const s = (t.metadata as Record<string, unknown>)?.session;
          return s ? String(s) : getSession(t.opened_at);
        })} />
        <BreakdownTable title="Macro Trend" groups={groupBy(closed, (t) => metaField(t, "macro_trend"))} />
        <BreakdownTable title="Zone Type" groups={groupBy(closed, (t) => metaField(t, "zone_type"))} />
        <BreakdownTable title="Zone Source" groups={groupBy(closed, (t) => metaField(t, "zone_source"))} />
        <BreakdownTable title="H1 Bias" groups={groupBy(closed, (t) => metaField(t, "h1_bias"))} />
        <BreakdownTable title="H1 Regime" groups={groupBy(closed, (t) => metaField(t, "h1_regime"))} />
      </div>
      </> : null}
    </div>
  );
}
