import { authFetch } from "./auth";

type Account = { label: string; dashboard_archived?: boolean; execution?: { worker_status?: string } };

export function isTradingAccount(account: Account): boolean {
  return !account.dashboard_archived && account.execution?.worker_status !== "retired";
}

type AccountsResponse = {
  accounts: Account[];
};

async function readAccountLabels(tradingOnly: boolean): Promise<string[]> {
  const response = await authFetch("/api/accounts");
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(body?.detail ?? `Accounts API failed with ${response.status}`);
  }
  const payload = await response.json() as AccountsResponse;
  return Array.from(
    new Set(payload.accounts
      .filter((account) => !tradingOnly || isTradingAccount(account))
      .map((account) => account.label.trim()).filter(Boolean)),
  ).sort((left, right) => left.localeCompare(right));
}

export function fetchAccountLabels(): Promise<string[]> {
  return readAccountLabels(false);
}

export function fetchTradingAccountLabels(): Promise<string[]> {
  return readAccountLabels(true);
}
