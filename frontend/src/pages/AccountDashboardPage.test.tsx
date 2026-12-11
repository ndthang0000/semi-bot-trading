// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, test, vi } from "vitest";
import { authFetch } from "../api/auth";
import { useNavigationStore } from "../store/navigationStore";
import { AccountDashboardPage } from "./AccountDashboardPage";

vi.mock("../api/auth", () => ({ authFetch: vi.fn() }));

test("archives and restores cards and opens the selected account's Journal", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const now = new Date().toISOString();
  const accounts = ["Exness Personal", "Exness Demo USD", "FTMO 10K"].map((label) => ({
    label, balance: 10000, equity: 10000, profit: 0, currency: "USD", snapshot_at: now,
    dashboard_archived: label === "Exness Personal",
    daily: { profit: 0, profit_pct: 0, bot_daily_loss_limit_pct: label === "FTMO 10K" ? 3 : null },
    execution: { worker_status: "offline", effective_enabled: false, hard_enabled: false },
    manual_trading_lock: {},
  }));
  vi.mocked(authFetch).mockImplementation(async (input, options) => {
    const path = String(input);
    if (path.endsWith("/dashboard")) {
      const label = decodeURIComponent(path.split("/").at(-2) ?? "");
      accounts.find((account) => account.label === label)!.dashboard_archived = JSON.parse(String(options?.body)).archived;
    }
    return new Response(JSON.stringify(path === "/api/accounts" ? { accounts } : { trades: [] }));
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const container = document.createElement("div");
  document.body.append(container);
  const root = createRoot(container);
  const click = async (scope: ParentNode, label: string) => {
    const item = [...scope.querySelectorAll("button, summary")].find((node) => node.textContent?.trim() === label);
    expect(item).toBeDefined();
    await act(async () => { (item as HTMLElement).click(); });
  };
  const waitFor = async (condition: () => boolean) => {
    for (let attempt = 0; attempt < 20 && !condition(); attempt += 1) {
      await act(async () => { await new Promise((resolve) => setTimeout(resolve, 10)); });
    }
    expect(condition()).toBe(true);
  };
  const requestedAccounts = () => vi.mocked(authFetch).mock.calls
    .filter(([url]) => String(url).startsWith("/api/trades?"))
    .map(([url]) => new URL(String(url), "http://localhost").searchParams.get("account_label"));
  try {
    await act(async () => root.render(<QueryClientProvider client={client}><AccountDashboardPage /></QueryClientProvider>));
    const ftmoMenu = () => container.querySelector<HTMLElement>('summary[aria-label="Actions for FTMO 10K"]');
    await waitFor(() => Boolean(ftmoMenu()));
    expect(container.textContent).toContain("Offline");
    expect(container.textContent).toContain("0.00% / 3.00%");
    expect(container.querySelector('summary[aria-label="Actions for Exness Personal"]')).toBeNull();
    expect([...container.querySelectorAll("button")].some((button) => button.textContent === "Exness Personal")).toBe(false);
    await click(container, "All active accounts");
    await waitFor(() => requestedAccounts().includes("Exness Demo USD"));
    expect(new Set(requestedAccounts())).toEqual(new Set(["FTMO 10K", "Exness Demo USD"]));

    const menu = ftmoMenu()!.closest("details")!;
    await act(async () => ftmoMenu()!.click());
    vi.mocked(authFetch).mockClear();
    await click(menu, "Archive account");
    await waitFor(() => !ftmoMenu());
    await waitFor(() => requestedAccounts().includes("Exness Demo USD"));
    expect(requestedAccounts()).toEqual(["Exness Demo USD"]);
    await click(container, "Archived accounts (2)");
    const ftmoRow = [...container.querySelectorAll("li")].find((row) => row.textContent?.includes("FTMO 10K"))!;
    await click(ftmoRow, "View Journal");
    expect(useNavigationStore.getState().journalAccount).toBe("FTMO 10K");
    await click(ftmoRow, "Unarchive");
    await waitFor(() => Boolean(ftmoMenu()));
  } finally {
    await act(async () => root.unmount());
    useNavigationStore.setState({ activePage: "chart", journalAccount: null });
    client.clear();
    container.remove();
    vi.unstubAllGlobals();
  }
});
