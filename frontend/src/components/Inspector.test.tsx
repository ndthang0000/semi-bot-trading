// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, vi } from "vitest";
import { useChartStore } from "../store/chartStore";
import type { ChartPayload, SetupCandidate } from "../types";
import { Inspector } from "./Inspector";

vi.mock("./inspector/LineReactionPanel", () => ({ LineReactionPanel: () => null }));

(globalThis as typeof globalThis & { IS_REACT_ACT_ENVIRONMENT: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

it("only shows Setups while an active candidate exists and returns to Zones when the last one expires", async () => {
  const candidate: SetupCandidate = {
    id: "test-setup", symbol: "XAUUSD", timeframe: "M15", playbook: "zone_reaction_v2",
    direction: "long", status: "watching", zone_reaction_state: "watching", score: 1,
    entry: null, stop_loss: null, take_profit: [], risk_reward: null, primary_zone_id: null,
    related_zone_ids: [], trigger_point_ids: [], reason: [], blocked_reason: [], expires_at: null, metadata: {},
  };
  const container = document.createElement("div");
  const root = createRoot(container);
  const originalTab = useChartStore.getState().inspectorTab;
  const render = (candidates: SetupCandidate[]) => act(async () => {
    const payload = { layers: { candles: [], setup_candidates: candidates } } as unknown as ChartPayload;
    root.render(<Inspector payload={payload} onZoneUpdated={vi.fn()} />);
  });
  const setupTab = () => Array.from(container.querySelectorAll(".inspector-tabs button"))
    .find(button => button.textContent?.startsWith("Setups")) as HTMLButtonElement | undefined;

  try {
    await render([]);
    expect(setupTab()).toBeUndefined();

    await render([candidate]);
    expect(setupTab()?.textContent).toBe("Setups1");
    await act(async () => setupTab()?.click());
    expect(useChartStore.getState().inspectorTab).toBe("setups");

    await render([{ ...candidate, status: "expired" }]);
    expect(setupTab()).toBeUndefined();
    expect(useChartStore.getState().inspectorTab).toBe("zones");
    expect(container.textContent).toContain("Selected");
  } finally {
    await act(async () => root.unmount());
    useChartStore.getState().setInspectorTab(originalTab);
  }
});
