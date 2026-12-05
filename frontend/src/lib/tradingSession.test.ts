import { describe, expect, it } from "vitest";
import { formatSessionRemaining, tradingSessionAt } from "./tradingSession";

describe("tradingSessionAt", () => {
  it.each([
    ["2026-09-12T00:00:00Z", "asian"],
    ["2026-09-12T06:59:00Z", "asian"],
    ["2026-09-12T07:00:00Z", "london"],
    ["2026-09-12T12:00:00Z", "london_ny"],
    ["2026-09-12T17:00:00Z", "new_york"],
    ["2026-09-12T21:00:00Z", "off_hours"],
    ["2026-09-12T23:59:00Z", "off_hours"],
  ])("maps %s to %s", (iso, expected) => {
    expect(tradingSessionAt(new Date(iso)).key).toBe(expected);
  });

  it.each([
    ["2026-11-30T19:37:00Z", "1h 23m"],
    ["2026-12-01T03:59:59+07:00", "1m"],
    ["2026-11-30T21:00:00Z", "3h 00m"],
    ["2026-11-30T23:59:00Z", "1m"],
    ["2026-12-01T00:00:00Z", "7h 00m"],
  ])("formats the remaining session time at %s as %s", (iso, expected) => {
    const now = new Date(iso);
    expect(formatSessionRemaining(now, tradingSessionAt(now))).toBe(expected);
  });
});
