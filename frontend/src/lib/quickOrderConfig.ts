import type { PlaybookKey } from "../types";

export function canOpenQuickOrder(selectedPlaybooks: PlaybookKey[], isLatest: boolean): boolean {
  return isLatest && selectedPlaybooks.includes("quick_order_v1");
}

export const DEFAULT_LIMIT_EXPIRY_MINUTES = 8 * 60;

export function quickOrderAccountLabels(labels: string[]): string[] {
  return labels.filter((label) => label.trim().toLowerCase() !== "exness personal");
}
