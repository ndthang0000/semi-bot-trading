import { describe, expect, it } from "vitest";
import { canOpenQuickOrder, DEFAULT_LIMIT_EXPIRY_MINUTES, quickOrderAccountLabels } from "./quickOrderConfig";

describe("Quick Order configuration", () => {
  it("requires Quick Order V1 and the latest chart window", () => {
    expect(canOpenQuickOrder(["line_reaction_v1"], true)).toBe(false);
    expect(canOpenQuickOrder(["quick_order_v1"], false)).toBe(false);
    expect(canOpenQuickOrder(["line_reaction_v1", "quick_order_v1"], true)).toBe(true);
  });

  it("defaults Limit orders to eight hours", () => {
    expect(DEFAULT_LIMIT_EXPIRY_MINUTES).toBe(480);
  });

  it("offers FTMO 10K and Exness Demo USD without the old Exness Personal account", () => {
    expect(quickOrderAccountLabels([
      "Exness Personal",
      "FTMO 10K",
      "Exness Demo USD",
    ])).toEqual(["FTMO 10K", "Exness Demo USD"]);
  });
});
