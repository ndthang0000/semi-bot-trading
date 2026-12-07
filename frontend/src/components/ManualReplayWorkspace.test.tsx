// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, expect, test, vi } from "vitest";
import { ManualReplayWorkspace } from "./ManualReplayWorkspace";
import type { ChartDrawingCreateInput } from "../api/chartDrawings";
import type { ChartDrawing } from "../types";
import {
  changeManualReplay, changePracticeDrawing, downloadManualReplayReport, readManualReplay, readManualReplayChart, startManualReplay,
  type ManualReplaySession,
} from "../api/manualReplay";

vi.mock("../api/manualReplay", () => ({
  changeManualReplay: vi.fn(),
  changePracticeDrawing: vi.fn(),
  listPracticeSessions: vi.fn(async () => []),
  downloadManualReplayReport: vi.fn(),
  readManualReplay: vi.fn(),
  readManualReplayChart: vi.fn(),
  startManualReplay: vi.fn(),
}));

vi.mock("./TradingChart", () => ({
  TradingChart: ({ onPracticeDraft, practiceDrawings, drawings }: {
    onPracticeDraft?: (draft: {
      direction: "long"; price: number; visual_start: string; visual_end: string; client_request_id: string;
    }) => void;
    practiceDrawings?: {
      create: (drawing: ChartDrawingCreateInput) => Promise<ChartDrawing>;
      remove: (drawing: ChartDrawing) => Promise<void>;
    };
    drawings: ChartDrawing[];
  }) => (<>
    <button type="button" disabled={!onPracticeDraft} onClick={() => onPracticeDraft?.({
      direction: "long", price: 3620.155, visual_start: "2026-12-02T08:30:00Z",
      visual_end: "2026-12-02T12:00:00Z", client_request_id: "test",
    })}>Plot Draft</button>
    <button type="button" disabled={!practiceDrawings} onClick={() => void practiceDrawings?.create({
      symbol: "XAUUSD", drawing_type: "fib_retracement", origin_timeframe: "H1", visible_timeframes: ["H1", "M15", "M5"],
      anchors: [{ time: "2026-12-02T08:00:00Z", price: 3600 }, { time: "2026-12-02T08:30:00Z", price: 3620 }],
    })}>Plot Fibonacci</button>
    {drawings.map(drawing => <button key={drawing.id} type="button" onClick={() => void practiceDrawings?.remove(drawing)}>
      Remove {drawing.drawing_type}
    </button>)}
  </>),
}));
vi.mock("./ContextStrip", () => ({ ContextStrip: () => null }));

(globalThis as typeof globalThis & { IS_REACT_ACT_ENVIRONMENT: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let root: Root | null = null;
let container: HTMLDivElement | null = null;

afterEach(async () => {
  await act(async () => root?.unmount());
  container?.remove();
  localStorage.clear();
  vi.resetAllMocks();
});

test.each([true, false])("Fibonacci can be temporary when the session is finished=%s", async (finished) => {
  const cursor = "2026-12-02T09:00:00+00:00";
  const session: ManualReplaySession = {
    id: "manual-fib", symbol: "XAUUSD", started_at: cursor, cursor_at: cursor, revision: 0, finished,
    run_id: finished ? "manual-fib" : null, default_expiry_hours: 24, lines: [], trades: [],
    closed_count: 0, total_r: 0, open_at_end: false, pending_at_end: false,
  };
  localStorage.setItem("semi-bot-manual-replay", session.id);
  vi.mocked(readManualReplay).mockResolvedValue(session);
  vi.mocked(readManualReplayChart).mockImplementation(async (_id, timeframe) => ({
    payload: { timeframe, replay: { as_of: cursor }, layers: {} },
    drawings: [], volume_error: null, previous_at: null, next_at: null,
  }) as unknown as Awaited<ReturnType<typeof readManualReplayChart>>);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  await act(async () => root!.render(
    <QueryClientProvider client={client}><ManualReplayWorkspace onExit={() => undefined} /></QueryClientProvider>,
  ));
  const button = (label: string) => [...container!.querySelectorAll("button")].find(item => item.textContent?.trim() === label);
  for (let attempt = 0; attempt < 15 && !button("Plot Fibonacci"); attempt += 1) {
    await act(async () => { await new Promise(resolve => setTimeout(resolve, 10)); });
  }
  expect(button("Plot Fibonacci")?.disabled).toBe(false);
  if (!finished) await act(async () => button("Vẽ tạm")!.click());
  await act(async () => button("Plot Fibonacci")!.click());
  expect(button("Remove fib_retracement")).toBeDefined();
  await act(async () => button("Remove fib_retracement")!.click());
  expect(button("Remove fib_retracement")).toBeUndefined();
  expect(changePracticeDrawing).not.toHaveBeenCalled();
});

test("the chart drawing creates a Draft and only a separate Arm enables it before advancing", async () => {
  const config = {
    recovery_mode: "price" as const, recovery_price: 8, recovery_ratio: 2, body_period: 20,
    stop_buffer_atr: 0.1, max_stop_h1_atr: 1, limit_offset: 0, limit_ttl_minutes: 60,
    risk_reward: 2.5, target_mode: "fixed_rr", partial_enabled: false, partial_trigger_r: 1,
    partial_fraction: 0, trade_sessions: ["london"],
  };
  const initial: ManualReplaySession = {
    id: "manual-test", symbol: "XAUUSD", started_at: "2026-12-02T09:00:00+00:00",
    cursor_at: "2026-12-02T09:00:00+00:00", revision: 0, finished: false,
    run_id: null, default_expiry_hours: 24, lines: [], trades: [], closed_count: 0,
    total_r: 0, open_at_end: false, pending_at_end: false,
    default_config: config,
    line_sessions: [{ value: "london", label: "London", start_utc: "07:00", end_utc: "12:00" }],
  };
  const line = {
    id: "line-test", direction: "long" as const, price: 3620.155, state: "draft",
    armed_at: initial.cursor_at, expires_at: "2026-12-02T12:00:00Z", ended_at: null,
    trade_id: null, events: [],
  };
  const afterAdd = { ...initial, revision: 1, lines: [line] };
  const afterArm = { ...afterAdd, revision: 2, lines: [{ ...line, state: "armed" }] };
  const afterStep = { ...afterArm, revision: 3, cursor_at: "2026-12-02T09:15:00+00:00" };
  vi.mocked(startManualReplay).mockResolvedValue(initial);
  vi.mocked(changeManualReplay).mockResolvedValueOnce(afterAdd).mockResolvedValueOnce(afterArm).mockResolvedValueOnce(afterStep)
    .mockResolvedValueOnce({ ...afterStep, revision: 4, finished: true, run_id: initial.id });
  vi.mocked(readManualReplayChart).mockImplementation(async (_id, timeframe) => ({
    payload: { timeframe, replay: { as_of: vi.mocked(changeManualReplay).mock.calls.length >= 3
      ? afterStep.cursor_at : initial.cursor_at }, layers: {} },
    drawings: [], volume_error: null, previous_at: null, next_at: null,
  }) as unknown as Awaited<ReturnType<typeof readManualReplayChart>>);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  const button = (label: string) => {
    const found = Array.from(container!.querySelectorAll("button")).find((item) => item.textContent === label);
    if (!found) throw new Error("Missing button " + label);
    return found;
  };
  const change = async (selector: string, value: string) => {
    const input = container!.querySelector<HTMLInputElement>(selector)!;
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(input, value);
      input.dispatchEvent(new Event("input", { bubbles: true }));
    });
  };
  const click = async (label: string) => {
    expect(button(label).disabled).toBe(false);
    await act(async () => {
      button(label).click();
      await new Promise((resolve) => setTimeout(resolve, 20));
    });
  };
  await act(async () => root!.render(
    <QueryClientProvider client={client}><ManualReplayWorkspace onExit={() => undefined} /></QueryClientProvider>,
  ));
  await change('input[type="datetime-local"]', "2026-12-02T09:00");
  await click("Bắt đầu");
  await act(async () => { await new Promise((resolve) => setTimeout(resolve, 20)); });
  await click("Plot Draft");
  expect(changeManualReplay).toHaveBeenCalledWith(initial, {
    kind: "draft", direction: "long", price: 3620.155,
    visual_start: "2026-12-02T08:30:00Z", visual_end: "2026-12-02T12:00:00Z",
  });
  expect(changeManualReplay).toHaveBeenCalledTimes(1);
  await click("Arm");
  expect(changeManualReplay).toHaveBeenCalledWith(afterAdd, { kind: "arm", line_id: line.id, reason: "" });
  await click("Next M15 →");
  expect(changeManualReplay).toHaveBeenCalledWith(afterArm, { kind: "next" });
  await act(async () => { await new Promise((resolve) => setTimeout(resolve, 20)); });
  await click("Kết thúc và lưu");
  expect(changeManualReplay).toHaveBeenCalledWith(afterStep, { kind: "finish" });
  await click("Tải báo cáo HTML");
  expect(downloadManualReplayReport).toHaveBeenCalledWith(initial.id);
});
