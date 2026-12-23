import { authFetch } from "./auth";
import type { ChartPayload } from "../types";

export type Mode = "current" | "replay";
export type Entry = {
  id: string;
  source: string;
  as_of: string;
  mode: Mode;
  previous_id: string | null;
  published: string;
};
export type Area = {
  id: string;
  display_id?: string;
  low: number;
  high: number;
  evidence_ids: string[];
  reason: string;
};
type Condition = { op: string; tf: string; ref: string };
export type Scenario = {
  display_id?: string;
  id: string;
  zone_id: string;
  thesis: string;
  counterargument: string;
  scenario_version: number;
  confirm: Condition;
  invalidate: Condition;
  objective_ids: string[];
  expires_at_utc: string;
  supporting_evidence: string[];
  counter_evidence: string[];
};
export type Report = Entry & {
  session_name?: string | null;
  review?: {
    summary: string[];
    partial: boolean;
    events: { at: string; label: string }[];
    watch: Record<string, string>;
    notes: Record<
      string,
      { why: string; basis: string[]; challenge: string; weakness: string; shared: boolean }
    >;
  };
  context?: {
    price?: number;
    atr?: number;
    bull?: string;
    bear?: string;
    profiles: Record<string, { poc: number; vah: number; val: number }>;
    gaps: Record<string, string[][]>;
    breaks: Record<string, string[][]>;
    zones: Record<string, string>;
  };
  update?: {
    price: number;
    at: string;
    zones: Record<string, string>;
    stale: boolean;
    complete: boolean;
  } | null;
  briefing: {
    symbol: string;
    data_status: string;
    missing: string[];
    summary: string;
    change: string;
    wait_for: string;
    reconsider_if: string;
    zones: Area[];
    scenarios: Scenario[];
    levels: Record<string, number>;
    evidence: Record<string, string>;
    priority_zone_ids: string[];
  };
  source_bars: Record<
    string,
    { tf: string; open_time: string; open: number; high: number; low: number; close: number; origin: string }
  >;
  tracking: {
    id: string;
    state: string;
    gap: number;
    checkpoint?: string;
    milestones?: Record<string, string>;
    mfe?: number;
    mae?: number;
  }[];
};
export type Job = { id: string; status: string; error?: string; as_of: string };
export type Latest = { report: Report | null; last_run: Job | null; last_failure: Job | null };
export type Illustration = { report: Report; zone: Area; scenario?: Scenario };

export async function analyst<T>(path: string, body?: object, signal?: AbortSignal): Promise<T> {
  const timeout = AbortSignal.timeout(15000);
  const response = await authFetch("/api/market-analyst" + path, {
    signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
    ...(body
      ? { method: "POST", body: JSON.stringify(body), headers: { "Content-Type": "application/json" } }
      : {}),
  });
  if (!response.ok)
    throw new Error(
      response.status === 429
        ? "Quá nhiều yêu cầu. Thử lại sau."
        : response.status === 404
          ? "Chưa có dữ liệu hoặc API chưa cập nhật."
          : "Lỗi API " + response.status,
    );
  return response.json();
}

export function availableAt(entry: Entry, replayAt?: string) {
  if (!replayAt) return true;
  const cursor = Date.parse(replayAt);
  return (
    Date.parse(entry.as_of) <= cursor && (entry.mode === "replay" || Date.parse(entry.published) <= cursor)
  );
}

export function blocked(report: Report, chart?: ChartPayload) {
  const last = chart?.layers.candles.at(-1);
  if (!chart || !last) return "Đang chờ nến trên chart.";
  if (report.briefing.symbol !== chart.symbol) return "Khác mã sản phẩm.";
  if (last.source !== report.source) return "Nguồn chart khác nguồn báo cáo.";
  if (!availableAt(report, chart.replay?.as_of)) return "Báo cáo chưa có ở thời điểm replay.";
  const end = chart.replay?.as_of ?? last.close_time ?? last.time;
  if (!(Date.parse(end) >= Date.parse(report.as_of))) return "Chart chưa đến mốc báo cáo.";
  const anchor = chart.layers.candles.find(
    (c) => Date.parse(c.close_time ?? c.time) >= Date.parse(report.as_of),
  );
  if (anchor?.source !== report.source) return "Không có nến cùng nguồn tại mốc báo cáo.";
  if (Date.parse(chart.layers.candles[0].time) >= Date.parse(report.as_of))
    return "Mốc báo cáo nằm ngoài chart.";
  return "";
}

export function zoneStyle(report: Report, zone: Area) {
  switch (report.context?.zones?.[zone.id]) {
    case "support":
      return { side: "BUY", color: "#34d399" };
    case "resistance":
      return { side: "SELL", color: "#fb565f" };
    default:
      return { side: "", color: "#a78bfa" };
  }
}

export function toggleZone(items: Illustration[], next: Illustration) {
  const active = items.filter((i) => i.report.id === next.report.id);
  const existing = active.find((i) => i.zone.id === next.zone.id);
  const rest = active.filter((i) => i.zone.id !== next.zone.id);
  if (existing && (!next.scenario || next.scenario.id === existing.scenario?.id)) return rest;
  return [...rest, next];
}

export function guides({ report, zone, scenario }: Illustration) {
  const lines = new Map<number, [string, string]>();
  const { color } = zoneStyle(report, zone);
  lines.set(zone.low, ["Đáy vùng", color]);
  lines.set(zone.high, ["Đỉnh vùng", color]);
  if (scenario) {
    const levels = report.briefing.levels;
    lines.set(levels[scenario.confirm.ref], ["Xác nhận", "#c4b5fd"]);
    lines.set(levels[scenario.invalidate.ref], ["Vô hiệu", "#fb7185"]);
    lines.set(levels[scenario.objective_ids[0]], ["Mục tiêu", "#2dd4bf"]);
  }
  return lines;
}

export function sortedAreas(report: Report) {
  const b = report.briefing;
  const priority = (z: Area) => {
    const i = b.priority_zone_ids.indexOf(z.id);
    return i === -1 ? 100 : i;
  };
  return [...b.zones].sort((x, y) => priority(x) - priority(y));
}

export function session(asOf: string) {
  const active = (timeZone: string, start: number, end: number) => {
    const hour = Number(
      new Intl.DateTimeFormat("en-GB", { timeZone, hour: "2-digit", hourCycle: "h23" }).format(
        new Date(asOf),
      ),
    );
    return start <= hour && hour < end;
  };
  return (
    [
      active("Asia/Tokyo", 9, 18) && "Tokyo",
      active("Europe/London", 8, 17) && "London",
      active("America/New_York", 8, 17) && "New York",
    ]
      .filter(Boolean)
      .join(" · ") || "Ngoài phiên chính"
  );
}

export type AreaOrder = "distance" | "priority" | "price";
export const distanceTo = (z: Area, p: number) => Math.max(0, z.low - p, p - z.high);
export function orderedAreas(report: Report, mode: AreaOrder, price?: number) {
  const zones = sortedAreas(report);
  if (mode === "price") return zones.sort((a, b) => b.high - a.high);
  if (mode !== "distance" || price == null) return zones;
  zones.sort((a, b) => distanceTo(a, price) - distanceTo(b, price));
  return zones;
}
export function visibleAreas(zones: Area[], price?: number) {
  if (price == null || zones.length <= 3) return zones;
  const lower = zones.find((z) => z.high < price),
    upper = zones.find((z) => z.low > price);
  const selected = new Set([lower, upper].filter((z): z is Area => !!z));
  for (const zone of zones) if (selected.size < 3) selected.add(zone);
  return zones.filter((z) => selected.has(z));
}
export const terminalState = (state?: string) =>
  ["invalidated", "expired", "completed", "ambiguous", "incomplete"].includes(state || "");
