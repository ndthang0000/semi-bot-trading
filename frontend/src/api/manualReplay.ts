import { authFetch } from "./auth";
import type { ChartDrawingCreateInput } from "./chartDrawings";
import type { LineSession } from "./lineReaction";
import type { LineConfig, LineDraft } from "../store/lineReactionStore";
import type { ChartDrawing, ChartPayload, ReplayLine, Timeframe, TradeOrder } from "../types";

const route = "/api/replay/manual-lines";

export type ManualReplaySession = {
  id: string;
  symbol: string;
  started_at: string;
  cursor_at: string;
  revision: number;
  finished: boolean;
  run_id: string | null;
  default_expiry_hours: number;
  default_config?: LineConfig;
  line_sessions?: LineSession[];
  lines: ReplayLine[];
  trades: TradeOrder[];
  closed_count: number;
  total_r: number;
  open_at_end: boolean;
  pending_at_end: boolean;
};

export type ReplayVolume = "today" | "prev";
export type PracticeSessionSummary = Pick<ManualReplaySession, "id" | "symbol" | "started_at" | "cursor_at"> & {
  finished: number;
  needs_upgrade?: number;
};

export type ManualReplayAction = (
  | { kind: "add"; direction: "long" | "short"; price: number; hours?: number }
  | ({ kind: "draft" } & Omit<LineDraft, "client_request_id">)
  | { kind: "save"; line_id: string; price: number; config: LineConfig; visual_end: string }
  | { kind: "arm"; line_id: string }
  | { kind: "move"; line_id: string; price: number }
  | { kind: "extend"; line_id: string; hours: number }
  | { kind: "cancel"; line_id: string }
  | { kind: "next" | "finish" }
) & { reason?: string };

async function checkedResponse(path: string, body?: unknown): Promise<Response> {
  const response = await authFetch(path, body === undefined ? undefined : {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    const detail = data?.detail;
    throw new Error(typeof detail === "string" ? detail
      : Array.isArray(detail) ? detail.map((item) => item.msg).join(", ") : "Manual Replay HTTP " + response.status);
  }
  return response;
}

export async function startManualReplay(start: string): Promise<ManualReplaySession> {
  return (await checkedResponse(route, { start })).json();
}

export async function readManualReplay(id: string): Promise<ManualReplaySession> {
  return (await checkedResponse(route + "/" + encodeURIComponent(id))).json();
}

export async function upgradePracticePricing(id: string): Promise<ManualReplaySession> {
  return (await checkedResponse(route + "/" + encodeURIComponent(id) + "/upgrade", {})).json();
}

export async function listPracticeSessions(): Promise<PracticeSessionSummary[]> {
  return (await (await checkedResponse(route)).json()).sessions;
}

export async function changeManualReplay(session: ManualReplaySession, action: ManualReplayAction): Promise<ManualReplaySession> {
  return (await checkedResponse(route + "/" + encodeURIComponent(session.id) + "/actions",
    { ...action, revision: session.revision })).json();
}

export async function changePracticeDrawing(session: ManualReplaySession, id: string | null, drawing: ChartDrawingCreateInput | null): Promise<{
  drawing: ChartDrawing | null; revision: number;
}> {
  return (await checkedResponse(route + "/" + encodeURIComponent(session.id) + "/drawings",
    { revision: session.revision, id, drawing })).json();
}

export async function readManualReplayChart(
  id: string, timeframe: Timeframe, limit: number, volume: ReplayVolume | null, reviewAt: string | null,
): Promise<{
  payload: ChartPayload; drawings: ChartDrawing[]; volume_error: string | null;
  previous_at: string | null; next_at: string | null;
}> {
  const params = new URLSearchParams({ timeframe, limit: String(Math.min(1500, Math.max(50, limit))) });
  if (volume) params.set("volume", volume);
  if (reviewAt) params.set("review_at", reviewAt);
  return (await checkedResponse(route + "/" + encodeURIComponent(id) + "/chart?" + params)).json();
}

export async function downloadManualReplayReport(id: string): Promise<void> {
  const blob = await (await checkedResponse(route + "/" + encodeURIComponent(id) + "/report")).blob();
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = id + ".html";
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
