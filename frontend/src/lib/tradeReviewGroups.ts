import type { TradeOrder, TradeReview, TradeReviewGroup } from "../types";
import { journalOrderTime } from "./journalTrade";

export function tradeReviewGroupId(trade: TradeOrder): string {
  const executionGroupId = trade.metadata?.execution_group_id;
  if (typeof executionGroupId === "string" && executionGroupId.trim()) {
    if (trade.playbook === "line_reaction_v1" && trade.review_signal_at) {
      return `${trade.source}:${trade.playbook}:${executionGroupId}:${trade.review_signal_at}`;
    }
    return `${trade.source}:${trade.playbook}:${executionGroupId}`;
  }
  return `order:${trade.id}`;
}

export function groupTradesForReview(trades: TradeOrder[]): TradeReviewGroup[] {
  const grouped = new Map<string, TradeOrder[]>();
  for (const trade of trades) {
    const id = tradeReviewGroupId(trade);
    grouped.set(id, [...(grouped.get(id) ?? []), trade]);
  }

  return Array.from(grouped, ([id, groupTrades]) => {
    const ordered = [...groupTrades].sort(compareRepresentativePriority);
    const review = preferredReview(ordered);
    return {
      id,
      trades: ordered,
      review,
      representative: { ...ordered[0], review },
    };
  }).sort((a, b) => tradeTime(b.representative).localeCompare(tradeTime(a.representative)));
}

export function groupAccountExecutions(group: TradeReviewGroup): TradeOrder[] {
  const byAccount = new Map<string, TradeOrder[]>();
  for (const trade of group.trades) {
    const account = trade.account_label || "Default";
    byAccount.set(account, [...(byAccount.get(account) ?? []), trade]);
  }
  return Array.from(byAccount.values(), (accountTrades) => [...accountTrades].sort(compareExecutionPriority)[0])
    .sort(compareRepresentativePriority);
}

export function filterTradeReviewGroupsByAccounts(
  groups: TradeReviewGroup[],
  accountLabels: string[],
): TradeReviewGroup[] {
  if (accountLabels.length === 0) return groups;
  const selected = new Set(accountLabels);

  return groups.flatMap((group) => {
    const trades = group.trades
      .filter((trade) => selected.has(trade.account_label || "Default"))
      .sort(compareRepresentativePriority);
    if (trades.length === 0) return [];
    return [{
      ...group,
      trades,
      representative: { ...trades[0], review: group.review },
    }];
  });
}

function preferredReview(trades: TradeOrder[]): TradeReview | null {
  return trades.find((trade) => isFtmo(trade) && trade.review)?.review
    ?? trades.find((trade) => trade.review)?.review
    ?? null;
}

function compareRepresentativePriority(a: TradeOrder, b: TradeOrder): number {
  const priority = (trade: TradeOrder) =>
    (trade.closed_at && trade.pnl_r !== null ? 100 : 0)
    + (trade.opened_at ? 30 : 0)
    + (isFtmo(trade) ? 15 : 0)
    + (trade.review ? 10 : 0);
  return priority(b) - priority(a) || tradeTime(b).localeCompare(tradeTime(a));
}

function compareExecutionPriority(a: TradeOrder, b: TradeOrder): number {
  const priority = (trade: TradeOrder) =>
    (trade.pnl_r !== null ? 40 : 0) + (trade.opened_at ? 20 : 0) + (trade.review ? 10 : 0);
  return priority(b) - priority(a) || tradeTime(b).localeCompare(tradeTime(a));
}

function isFtmo(trade: TradeOrder): boolean {
  return (trade.account_label || "").toLowerCase().includes("ftmo");
}

function tradeTime(trade: TradeOrder): string {
  return journalOrderTime(trade) ?? "";
}
