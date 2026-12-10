// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, test, vi } from "vitest";
import { JournalPage } from "./JournalPage";
import type { TradeOrder } from "../types";

test("offers registered accounts without trades and lets the user select several", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const storageKey = "semi-bot-journal-filters-v2";
  localStorage.setItem(storageKey, JSON.stringify({ account: "Exness Personal" }));
  const client = new QueryClient();
  client.setQueryData(["account-labels"], ["Exness Personal", "FTMO 10K"]);
  client.setQueryData(["journal-trades", "limit=500&backtest=false"], { trades: [] });
  const container = document.createElement("div");
  document.body.append(container);
  const root = createRoot(container);

  try {
    await act(async () => root.render(<QueryClientProvider client={client}><JournalPage /></QueryClientProvider>));
    const menu = container.querySelector("details")!;
    const trigger = menu.querySelector("summary")!;
    expect(trigger.textContent).toBe("Exness Personal");
    await act(async () => trigger.click());
    const ftmo = [...menu.querySelectorAll("label")].find((label) => label.textContent === "FTMO 10K");
    expect(ftmo).toBeDefined();
    await act(async () => ftmo!.querySelector("input")!.click());
    expect(menu.open).toBe(true);
    expect(trigger.textContent).toBe("2 accounts selected");
    expect(JSON.parse(localStorage.getItem(storageKey)!).accounts).toEqual(["Exness Personal", "FTMO 10K"]);
    await act(async () => menu.querySelector("button")!.click());
    expect(trigger.textContent).toBe("All accounts");
  } finally {
    await act(async () => root.unmount());
    client.clear();
    container.remove();
    localStorage.removeItem(storageKey);
    vi.unstubAllGlobals();
  }
});

test("shows each selected account order, puts pending first, and reviews the closed sibling", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const storageKey = "semi-bot-journal-filters-v2";
  localStorage.setItem(storageKey, JSON.stringify({ accounts: ["FTMO 10K", "Exness Demo USD"] }));
  const trade = (id: string, account_label: string, metadata: TradeOrder["metadata"], overrides: Partial<TradeOrder>): TradeOrder => ({
    id, trade_idea_id: id, account_label, metadata, playbook: "line_reaction_v1", source: "live",
    status: "closed", side: "buy", direction: "long", order_type: "limit",
    quantity: 0.05, entry_price: 3770, stop_loss: 3760, take_profit: [3790],
    opened_at: "2026-12-10T01:00:00Z", closed_at: "2026-12-10T01:30:00Z",
    close_price: 3790, pnl: 100, pnl_r: 2, hidden_on_chart: false, ...overrides,
  });
  const pending = { status: "pending_fill", created_at: "2026-12-10T02:45:00Z",
    opened_at: null, closed_at: null, close_price: null, pnl: null, pnl_r: null };
  const client = new QueryClient();
  client.setQueryData(["account-labels"], ["FTMO 10K", "Exness Demo USD"]);
  client.setQueryData(["journal-trades", "limit=500&backtest=false"], { trades: [
    trade("ftmo-pending", "FTMO 10K", { execution_group_id: "pending" }, pending),
    trade("exness-pending", "Exness Demo USD", { execution_group_id: "pending" }, pending),
    trade("ftmo-cancelled", "FTMO 10K", { execution_group_id: "closed" }, { ...pending, status: "cancelled", created_at: "2026-12-10T01:00:00Z" }),
    trade("exness-closed", "Exness Demo USD", { execution_group_id: "closed", broker_position_entry_price: 3769.5 }, {}),
  ] });
  const container = document.createElement("div");
  document.body.append(container);
  const root = createRoot(container);
  const rowTexts = () => [...container.querySelectorAll("tbody tr")].map((row) => row.textContent);
  try {
    await act(async () => root.render(<QueryClientProvider client={client}><JournalPage /></QueryClientProvider>));
    expect(rowTexts()).toHaveLength(4);
    expect(rowTexts()[0]).toContain("02:45");
    expect(rowTexts().slice(0, 2).every((row) => row?.includes("Pending limit"))).toBe(true);
    expect(rowTexts().find((row) => row?.includes("2.00R"))).toContain("3769.50");
    const pendingButton = [...container.querySelectorAll("button")].find((button) => button.textContent?.startsWith("Pending limit"))!;
    await act(async () => pendingButton.click());
    expect(rowTexts()).toHaveLength(2);
    const allStatuses = [...container.querySelectorAll("button")].find((button) => button.textContent === "All 4")!;
    await act(async () => allStatuses.click());
    const queue = [...container.querySelectorAll("button")].find((button) => button.textContent === "Review Queue")!;
    await act(async () => queue.click());
    expect(rowTexts()).toHaveLength(1);
    expect(rowTexts()[0]).toContain("Exness Demo USD");
    expect(rowTexts()[0]).toContain("Closed");
  } finally {
    await act(async () => root.unmount());
    client.clear();
    container.remove();
    localStorage.removeItem(storageKey);
    vi.unstubAllGlobals();
  }
});
