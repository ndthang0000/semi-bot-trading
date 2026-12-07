// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, test, vi } from "vitest";
import { JournalPage } from "./JournalPage";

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
