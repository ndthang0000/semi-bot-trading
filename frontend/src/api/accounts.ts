import { authFetch } from "./auth";

type AccountsResponse = {
  accounts: Array<{ label: string; execution?: { worker_status?: string } }>;
};

async function readAccountLabels(excludeRetired: boolean): Promise<string[]> {
  const response = await authFetch("/api/accounts");
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(body?.detail ?? `Accounts API failed with ${response.status}`);
  }
  const payload = await response.json() as AccountsResponse;
  return Array.from(
    new Set(payload.accounts
      .filter((account) => !excludeRetired || account.execution?.worker_status !== "retired")
      .map((account) => account.label.trim()).filter(Boolean)),
  ).sort((left, right) => left.localeCompare(right));
}

export function fetchAccountLabels(): Promise<string[]> {
  return readAccountLabels(false);
}

export function fetchNonRetiredAccountLabels(): Promise<string[]> {
  return readAccountLabels(true);
}
