// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, vi } from "vitest";
import { useChartStore } from "../store/chartStore";
import type { ChartPayload, SetupCandidate } from "../types";
import { Inspector } from "./Inspector";

vi.mock("./inspector/LineReactionPanel", () => ({ LineReactionPanel: () => null }));
vi.mock("./inspector/M15RecoveryPanel", () => ({ M15RecoveryPanel: () => <div>Recovery settings</div> }));

(globalThis as typeof globalThis & { IS_REACT_ACT_ENVIRONMENT: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

it("separates Recovery from Zones and falls back when disabled or replaying", async () => {
  const container = document.createElement("div");
  const root = createRoot(container);
  const { selectedPlaybooks, inspectorTab } = useChartStore.getState();
  const payload = { layers: { candles: [] } } as unknown as ChartPayload;
  const tab = () => Array.from(container.querySelectorAll("button")).find(b => b.textContent === "M15 Recovery");
  const render = (enabled: boolean, isReplay = false) => act(async () => {
    useChartStore.setState({ selectedPlaybooks: enabled ? ["m15_recovery_v1"] : [] });
    root.render(<Inspector payload={payload} onZoneUpdated={vi.fn()} isReplay={isReplay} />);
  });
  try {
    useChartStore.setState({ inspectorTab: "zones" });
    await render(false);
    expect(tab()).toBeUndefined();
    for (const replay of [false, true]) {
      await render(true);
      expect(container.textContent).not.toContain("Recovery settings");
      await act(async () => tab()?.click());
      expect(container.textContent).toContain("Recovery settings");
      expect(container.textContent).not.toContain("Selected");
      await render(replay, replay);
      expect(tab()).toBeUndefined();
      expect(useChartStore.getState().inspectorTab).toBe("zones");
      expect(container.textContent).toContain("Selected");
    }
  } finally {
    await act(async () => root.unmount());
    useChartStore.setState({ selectedPlaybooks, inspectorTab });
  }
});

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
