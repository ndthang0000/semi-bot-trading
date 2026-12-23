import { describe, expect, it, vi, afterEach } from "vitest";
import { toggleZone, zoneStyle, orderedAreas, visibleAreas, terminalState, analyst, availableAt, blocked, guides, session, sortedAreas, type Report } from "./analyst";
import type { ChartPayload } from "../types";
import { authFetch } from "./auth";

vi.mock("./auth", () => ({ authFetch: vi.fn() }));
const source = "mt5:XAUUSDm",
  as_of = "2026-12-10T07:30:00Z";
const zone = { id: "a", low: 3767, high: 3773, reason: "", evidence_ids: [] };
const report = {
  source,
  as_of,
  briefing: {
    symbol: "XAUUSD",
    levels: { c: 3773, i: 3767, t: 3800 },
    zones: [zone, { ...zone, id: "b" }],
    priority_zone_ids: ["b"],
  },
} as unknown as Report;
function chart() {
  return {
    symbol: "XAUUSD",
    layers: { candles: [{ time: "2026-12-10T07:15:00Z", close_time: as_of, source }] },
  } as ChartPayload;
}

describe("AI Analyst chart boundary", () => {
  it("gates actual publications by publication time, simulated reports by cutoff", () => {
    const c = chart();
    const published = "2026-12-10T07:35:00Z";
    const live = {...report, mode: "current" as const, published};
    const simulated = {...live, mode: "replay" as const};
    c.replay = {as_of} as ChartPayload["replay"];
    expect(availableAt(live,as_of)).toBe(false);
    expect(availableAt(simulated,as_of)).toBe(true);
    expect(blocked(live,c)).toBeTruthy();
    expect(blocked(simulated,c)).toBe("");
    c.replay = {as_of:published} as ChartPayload["replay"];
    expect(blocked(live,c)).toBe("");
  });
  it("allows the exact closed candle, blocks missing or different sources and symbols", () => {
    const c = chart();
    expect(blocked(report, c)).toBe("");
    expect(blocked(report, { ...c, symbol: "EURUSD" })).toBeTruthy();
    c.layers.candles[0].source = undefined;
    expect(blocked(report, c)).toBeTruthy();
    c.layers.candles[0].source = "mt5:XAUUSDc";
    expect(blocked(report, c)).toBeTruthy();
  });
  it("does not leak the report into earlier replay or a window after the cutoff", () => {
    const c = chart();
    c.replay = { as_of: "2026-12-10T07:29:59Z" } as ChartPayload["replay"];
    expect(blocked(report, c)).toBeTruthy();
    c.replay = undefined;
    c.layers.candles[0].time = as_of;
    expect(blocked(report, c)).toBeTruthy();
  });
  it("checks both the newest feed and the feed at the report", () => {
    const c = chart();
    c.layers.candles.push({ ...c.layers.candles[0], time: as_of, close_time: "2026-12-10T07:45:00Z" });
    c.layers.candles[0].source = "mt5:XAUUSDc";
    expect(blocked(report, c)).toBeTruthy();
  });
  it("deduplicates trigger boundaries without altering prices or ranking in the report", () => {
    expect(sortedAreas(report)[0].id).toBe("b");
    expect(report.briefing.zones[0].id).toBe("a");
    const s = {
      confirm: { ref: "c" },
      invalidate: { ref: "i" },
      objective_ids: ["t"],
    } as Report["briefing"]["scenarios"][number];
    const lines = guides({ report, zone, scenario: s });
    expect([...lines.keys()]).toEqual([3767, 3773, 3800]);
    expect(lines.get(3767)?.[0]).toBe("Vô hiệu");
  });
  it("adjusts session labels for London DST", () => {
    expect(session(as_of)).not.toContain("London");
    expect(session("2026-06-10T07:30:00Z")).toContain("London");
  });
});

describe("AI Analyst requests", () => {
  afterEach(() => vi.clearAllMocks());
  it("uses analyst-only endpoints for feedback and never writes to a line", async () => {
    vi.mocked(authFetch).mockResolvedValue(new Response("{}"));
    await analyst("/feedback", { rating: "missing_zone" });
    expect(authFetch).toHaveBeenCalledTimes(1);
    expect(authFetch).toHaveBeenCalledWith(
      "/api/market-analyst/feedback",
      expect.objectContaining({ method: "POST" }),
    );
  });
  it("surfaces network and rate limit failures", async () => {
    vi.mocked(authFetch)
      .mockRejectedValueOnce(new Error("offline"))
      .mockResolvedValueOnce(new Response("", { status: 429 }));
    await expect(analyst("/latest")).rejects.toThrow("offline");
    await expect(analyst("/runs", {})).rejects.toThrow("Quá nhiều");
  });
});

it("orders by price or distance without dropping the opposite side",()=>{
  const zones=[101,102,103,85].map((low,i)=>({...zone,id:String(i),low,high:low+0.5}));
  const ranked=orderedAreas({...report,briefing:{...report.briefing,zones}},"distance",100);
  expect(visibleAreas(ranked,100).map(z=>z.low)).toEqual([101,102,85]);
  expect(orderedAreas({...report,briefing:{...report.briefing,zones}},"price")[0].low).toBe(103);
  expect(terminalState("invalidated")).toBe(true);
  expect(terminalState("confirmed")).toBe(false);
});

it("toggles each zone independently and uses the original role",()=>{
 const r={...report,id:"A",context:{zones:{a:"support",b:"resistance"},profiles:{},gaps:{},breaks:{}}};
 const a={report:r,zone};
 const b={report:r,zone:r.briefing.zones[1]};
 const both=toggleZone(toggleZone([],a),b);
 expect(both).toEqual([a,b]);
 expect(zoneStyle(r,zone).side).toBe("BUY");
 expect(zoneStyle(r,b.zone).side).toBe("SELL");
 expect(zoneStyle(report,zone).side).toBe("");
 expect(toggleZone(both,a)).toEqual([b]);
 expect(toggleZone([b],b)).toEqual([]);
 expect(toggleZone(both,{...a,report:{...r,id:"B"}})).toHaveLength(1);
 const scenario={...a,scenario:{id:"s"} as Report["briefing"]["scenarios"][number]};
 expect(toggleZone(both,scenario)).toEqual([b,scenario]);
 expect(toggleZone([b,scenario],scenario)).toEqual([b]);
});
