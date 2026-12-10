import { describe, expect, it } from "vitest";
import type { TradeOrder, TradeReview } from "../types";
import {
  filterTradeReviewGroupsByAccounts,
  groupAccountExecutions,
  groupTradesForReview,
  tradeReviewGroupId,
} from "./tradeReviewGroups";

function trade(id: string, account: string, groupId?: string, pnlR: number | null = 1): TradeOrder {
  return {
    id,
    trade_idea_id: `idea-${id}`,
    account_label: account,
    playbook: "manual_ai_v1",
    direction: "long",
    side: "buy",
    order_type: "limit",
    status: pnlR === null ? "cancelled" : "closed",
    entry_price: 4400,
    stop_loss: 4390,
    take_profit: [4420],
    quantity: 1,
    opened_at: pnlR === null ? null : "2026-09-04T10:00:00+00:00",
    closed_at: "2026-09-04T11:00:00+00:00",
    close_price: pnlR === null ? null : 4420,
    pnl: pnlR === null ? null : 100,
    pnl_r: pnlR,
    hidden_on_chart: false,
    source: "live",
    metadata: groupId ? { execution_group_id: groupId } : {},
    review: null,
  };
}

function review(orderId: string): TradeReview {
  return {
    id: `review-${orderId}`,
    trade_order_id: orderId,
    grade: "A",
    verdict: "good_trade",
    mistake_tags: [],
    should_trade_again: "yes",
    comment: "",
    reviewer: "human",
    created_at: "2026-09-04T12:00:00+00:00",
    updated_at: "2026-09-04T12:00:00+00:00",
    metadata: {},
    strategy_review: {},
    operator_review: {},
  };
}

describe("trade review groups", () => {
  it("groups account executions by the shared execution id and prefers FTMO", () => {
    const exness = trade("exness", "Exness Personal", "setup-1", 0.33);
    const ftmo = trade("ftmo", "FTMO 100K 2-Step", "setup-1", -0.11);
    const groups = groupTradesForReview([exness, ftmo]);

    expect(groups).toHaveLength(1);
    expect(groups[0].representative.id).toBe("ftmo");
    expect(groupAccountExecutions(groups[0])).toHaveLength(2);
  });

  it("uses the selected account execution as the filtered representative", () => {
    const exness = trade("exness", "Exness Personal", "setup-1", 0.33);
    const ftmo = trade("ftmo", "FTMO 100K 2-Step", "setup-1", -0.11);
    ftmo.review = review(ftmo.id);
    const groups = groupTradesForReview([exness, ftmo]);

    const filtered = filterTradeReviewGroupsByAccounts(groups, ["Exness Personal"]);

    expect(filtered).toHaveLength(1);
    expect(filtered[0].representative.id).toBe("exness");
    expect(filtered[0].representative.account_label).toBe("Exness Personal");
    expect(filtered[0].trades.map((item) => item.id)).toEqual(["exness"]);
    expect(filtered[0].review?.trade_order_id).toBe("ftmo");
    expect(filtered[0].representative.review?.trade_order_id).toBe("ftmo");
  });

  it("keeps executions from any selected account without duplicating the group", () => {
    const groups = groupTradesForReview([
      trade("other", "FTMO 100K 2-Step", "setup-1"),
      trade("exness", "Exness Personal", "setup-1"),
      trade("ftmo", "FTMO 10K", "setup-1"),
      trade("unrelated", "FTMO 100K 2-Step", "setup-2"),
    ]);

    const filtered = filterTradeReviewGroupsByAccounts(groups, ["Exness Personal", "FTMO 10K"]);

    expect(filtered).toHaveLength(1);
    expect(filtered[0].trades.map((item) => item.id)).toEqual(["ftmo", "exness"]);
    expect(filterTradeReviewGroupsByAccounts(groups, [])).toBe(groups);
  });

  it("keeps orders without a verified group identity separate", () => {
    const first = trade("one", "FTMO 100K 2-Step");
    const second = trade("two", "Exness Personal");

    expect(tradeReviewGroupId(first)).not.toBe(tradeReviewGroupId(second));
    expect(groupTradesForReview([first, second])).toHaveLength(2);
  });

  it("keeps different M15 signals on the same Line in separate review groups", () => {
    const orders = [
      { ...trade("ftmo", "FTMO 10K", "same-line"), review_signal_at: "2026-12-09T15:00:00Z" },
      { ...trade("exness-later", "Exness Demo USD", "same-line"), review_signal_at: "2026-12-09T15:15:00Z" },
      { ...trade("exness-same", "Exness Demo USD", "same-line"), review_signal_at: "2026-12-09T15:00:00Z" },
    ].map((order) => ({ ...order, playbook: "line_reaction_v1" }));
    expect(groupTradesForReview(orders).map((group) => group.trades.length).sort()).toEqual([1, 2]);
  });

  it("shares an existing sibling review with the representative", () => {
    const exness = trade("exness", "Exness Personal", "setup-1");
    exness.review = review(exness.id);
    const ftmo = trade("ftmo", "FTMO 100K 2-Step", "setup-1");
    const [group] = groupTradesForReview([exness, ftmo]);

    expect(group.review?.grade).toBe("A");
    expect(group.representative.review?.trade_order_id).toBe("exness");
  });

  it("uses the filled execution instead of cancelled replacement tickets", () => {
    const cancelled = trade("cancelled", "FTMO 100K 2-Step", "setup-1", null);
    const filled = trade("filled", "FTMO 100K 2-Step", "setup-1", 1.2);
    const [group] = groupTradesForReview([cancelled, filled]);

    expect(group.representative.id).toBe("filled");
    expect(groupAccountExecutions(group)[0].id).toBe("filled");
  });
});
