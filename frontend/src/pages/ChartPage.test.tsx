// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, test, vi } from "vitest";
import { fetchChartPayload } from "../api/chart";
import { useChartStore } from "../store/chartStore";
import { useQuickOrderStore } from "../store/quickOrderStore";
import type { ChartPayload } from "../types";
import type { CandleWindow } from "../lib/candleWindow";
import { ChartPage } from "./ChartPage";

vi.mock("../api/chart", () => ({
  fetchChartPayload: vi.fn(),
  fetchReplayLineRuns: vi.fn(async () => []),
  fetchReplayTimeline: vi.fn(),
  fetchSpreadSummary: vi.fn(async () => null),
}));
vi.mock("../api/accounts", () => ({ fetchAccountLabels: vi.fn(async () => []) }));
vi.mock("../api/chartDrawings", () => ({ fetchChartDrawings: vi.fn(async () => []) }));
vi.mock("../components/ContextStrip", () => ({ ContextStrip: () => null }));
vi.mock("../components/Inspector", () => ({ Inspector: () => null }));
vi.mock("../components/ManualReplayWorkspace", () => ({ ManualReplayWorkspace: () => null }));
vi.mock("../components/ReplayControls", () => ({ ReplayControls: () => null }));
vi.mock("../components/mobile/MobileBottomSheet", () => ({ MobileBottomSheet: () => null }));
vi.mock("../components/TopBar", () => ({
  TopBar: ({ onCandleWindowChange }: { onCandleWindowChange: (patch: Partial<CandleWindow>) => void }) => (
    <button type="button" onClick={() => onCandleWindowChange({ at: "2026-10-01T09:00:00+00:00", startIndex: null })}>
      Go to history
    </button>
  ),
}));
vi.mock("../components/TradingChart", () => ({
  TradingChart: ({ payload, onLoadOlder }: { payload: ChartPayload; onLoadOlder?: () => void }) => (
    <div data-chart>
      <span>{payload.range.limit}</span>
      <button type="button" disabled={!onLoadOlder} onClick={() => onLoadOlder?.()}>Scroll left</button>
    </div>
  ),
}));

(globalThis as typeof globalThis & { IS_REACT_ACT_ENVIRONMENT: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

function payload(limit: number): ChartPayload {
  return {
    range: { start: limit === 300 ? "2026-12-01" : "2026-11-01", limit, has_older: true },
    layers: { candles: [], trades: [] },
  } as unknown as ChartPayload;
}

test("keeps the same chart through failed paging and retry, then closes Quick Order on a date jump", async () => {
  const originalLocation = window.location.pathname + window.location.search;
  window.history.replaceState(null, "", "/");
  const originalPlaybooks = useChartStore.getState().selectedPlaybooks;
  useChartStore.getState().setLimit(300);
  useChartStore.getState().setSelectedPlaybooks(["quick_order_v1"]);
  useQuickOrderStore.getState().setOpen(true);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const container = document.createElement("div");
  document.body.append(container);
  const root = createRoot(container);
  let finishRetry: ((value: ChartPayload) => void) | undefined;
  const retry = new Promise<ChartPayload>((resolve) => { finishRetry = resolve; });
  let expandedRequests = 0;
  vi.mocked(fetchChartPayload).mockImplementation(async ({ limit }) => {
    if (limit === 300) return payload(limit);
    if (++expandedRequests === 1) throw new Error("Temporary network error");
    return retry;
  });

  const flush = async (predicate: () => boolean) => {
    for (let attempt = 0; attempt < 30 && !predicate(); attempt += 1) {
      await act(async () => { await new Promise((resolve) => setTimeout(resolve, 10)); });
    }
    expect(predicate()).toBe(true);
  };
  const click = async (name: string) => {
    const button = Array.from(container.querySelectorAll("button")).find((item) => item.textContent?.trim() === name);
    expect(button?.disabled).toBe(false);
    await act(async () => { button!.click(); });
  };

  try {
    await act(async () => root.render(<QueryClientProvider client={client}><ChartPage /></QueryClientProvider>));
    await flush(() => Boolean(container.querySelector("[data-chart]")));
    const chart = container.querySelector("[data-chart]");
    await click("Scroll left");
    await flush(() => container.textContent?.includes("Tải lại nến cũ") ?? false);
    expect(container.querySelector("[data-chart]")).toBe(chart);
    expect(chart?.textContent).toContain("300");

    await click("Tải lại nến cũ");
    await flush(() => expandedRequests === 2);
    expect(container.querySelector("[data-chart]")).toBe(chart);
    await act(async () => finishRetry!(payload(600)));
    await flush(() => chart?.textContent?.includes("600") ?? false);

    expect(useQuickOrderStore.getState().open).toBe(true);
    await act(async () => useChartStore.getState().toggleSelectedPlaybook("quick_order_v1", false));
    expect(useQuickOrderStore.getState().open).toBe(false);
    await act(async () => useChartStore.getState().toggleSelectedPlaybook("quick_order_v1", true));
    expect(useQuickOrderStore.getState().open).toBe(false);
    await act(async () => useQuickOrderStore.getState().setOpen(true));

    await click("Go to history");
    await flush(() => vi.mocked(fetchChartPayload).mock.calls.some(([query]) => Boolean(query.end)));
    expect(useQuickOrderStore.getState().open).toBe(false);
  } finally {
    await act(async () => root.unmount());
    client.clear();
    container.remove();
    useChartStore.getState().setSelectedPlaybooks(originalPlaybooks);
    useQuickOrderStore.getState().setOpen(false);
    window.history.replaceState(null, "", originalLocation);
    vi.clearAllMocks();
  }
});

test("T changes the chart query and URL while preserving the selected historical time", async () => {
  const originalLocation = window.location.pathname + window.location.search;
  const originalTimeframe = useChartStore.getState().timeframe;
  window.history.replaceState(null, "", "/?tf=H1&limit=300&at=2026-10-01T09%3A00%3A00Z");
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const container = document.createElement("div");
  document.body.append(container);
  const root = createRoot(container);
  vi.mocked(fetchChartPayload).mockResolvedValue(payload(300));
  const pressT = (target: EventTarget) => target.dispatchEvent(
    new KeyboardEvent("keydown", { key: "t", code: "KeyT", bubbles: true, cancelable: true }),
  );
  try {
    await act(async () => root.render(<QueryClientProvider client={client}><ChartPage /></QueryClientProvider>));
    const input = document.createElement("input");
    container.append(input);
    await act(async () => { pressT(input); });
    expect(new URLSearchParams(window.location.search).get("tf")).toBe("H1");
    input.remove();

    await act(async () => { pressT(window); });
    const search = new URLSearchParams(window.location.search);
    expect(search.get("tf")).toBe("M15");
    expect(search.get("at")).toBe("2026-10-01T09:00:00.000Z");
    expect(fetchChartPayload).toHaveBeenCalledWith(expect.objectContaining({
      timeframe: "M15", end: "2026-10-01T09:00:00+00:00",
    }));
    await act(async () => { pressT(window); });
    expect(new URLSearchParams(window.location.search).get("tf")).toBe("H1");
  } finally {
    await act(async () => root.unmount());
    client.clear();
    container.remove();
    useChartStore.getState().setTimeframe(originalTimeframe);
    window.history.replaceState(null, "", originalLocation);
    vi.resetAllMocks();
  }
});
