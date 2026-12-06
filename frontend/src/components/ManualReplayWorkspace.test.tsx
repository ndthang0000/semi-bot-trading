// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, expect, test, vi } from "vitest";
import { ManualReplayWorkspace } from "./ManualReplayWorkspace";
import {
  changeManualReplay, downloadManualReplayReport, readManualReplayChart, startManualReplay,
  type ManualReplaySession,
} from "../api/manualReplay";

vi.mock("../api/manualReplay", () => ({
  changeManualReplay: vi.fn(),
  downloadManualReplayReport: vi.fn(),
  readManualReplay: vi.fn(),
  readManualReplayChart: vi.fn(),
  startManualReplay: vi.fn(),
}));

vi.mock("./TradingChart", () => ({
  TradingChart: ({ onReplayPricePick }: { onReplayPricePick?: (price: number) => void }) => (
    <button type="button" disabled={!onReplayPricePick} onClick={() => onReplayPricePick?.(3620.155)}>
      Plot price
    </button>
  ),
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

test("clicking the chart records the chosen Line before advancing M15 and saving", async () => {
  const initial: ManualReplaySession = {
    id: "manual-test", symbol: "XAUUSD", started_at: "2026-12-02T09:00:00+00:00",
    cursor_at: "2026-12-02T09:00:00+00:00", revision: 0, finished: false,
    run_id: null, default_expiry_hours: 24, lines: [], trades: [], closed_count: 0,
    total_r: 0, open_at_end: false, pending_at_end: false,
  };
  const afterAdd = { ...initial, revision: 1 };
  const afterStep = { ...afterAdd, revision: 2, cursor_at: "2026-12-02T09:15:00+00:00" };
  vi.mocked(startManualReplay).mockResolvedValue(initial);
  vi.mocked(changeManualReplay).mockResolvedValueOnce(afterAdd).mockResolvedValueOnce(afterStep)
    .mockResolvedValueOnce({ ...afterStep, revision: 3, finished: true, run_id: initial.id });
  vi.mocked(readManualReplayChart).mockImplementation(async (_id, timeframe) => ({
    payload: { timeframe, replay: { as_of: vi.mocked(changeManualReplay).mock.calls.length >= 2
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
  await change('input[aria-label="Lý do"]', "H1 retest");
  await click("+ LONG");
  await click("Plot price");
  expect(changeManualReplay).toHaveBeenCalledWith(initial, {
    kind: "add", direction: "long", price: 3620.155, reason: "H1 retest",
  });
  await click("Next M15 →");
  expect(changeManualReplay).toHaveBeenCalledWith(afterAdd, { kind: "next" });
  await act(async () => { await new Promise((resolve) => setTimeout(resolve, 20)); });
  await click("Kết thúc và lưu");
  expect(changeManualReplay).toHaveBeenCalledWith(afterStep, { kind: "finish" });
  await click("Tải báo cáo HTML");
  expect(downloadManualReplayReport).toHaveBeenCalledWith(initial.id);
});
