import { describe, expect, it } from "vitest";
import { parseChartTime, readCandleWindow, writeCandleWindow } from "./candleWindow";

const defaults = { timeframe: "H1", limit: 300 } as const;

describe("Candle Window URL", () => {
  it("restores an exact UTC date, timeframe and candle limit from a shared URL", () => {
    const window = readCandleWindow("?at=2026-12-02T16%3A30%3A00%2B07%3A00&tf=M15&limit=600&start=40", defaults);
    expect(window).toEqual({ timeframe: "M15", limit: 600, startIndex: null, at: "2026-12-02T09:30:00+00:00" });
    expect(readCandleWindow(writeCandleWindow("?tab=chart", window), defaults)).toEqual(window);
    expect(writeCandleWindow("?tab=chart", window)).toContain("tab=chart");
  });

  it("interprets date inputs as UTC and bounds window settings", () => {
    expect(parseChartTime("2026-12-02T09:30")).toBe("2026-12-02T09:30:00+00:00");
    expect(parseChartTime("not a date")).toBeNull();
    expect(readCandleWindow("?tf=invalid&limit=99000&start=25", defaults)).toEqual({
      timeframe: "H1", limit: 15000, startIndex: 25, at: null,
    });
  });
});
