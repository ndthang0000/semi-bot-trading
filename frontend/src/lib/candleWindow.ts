import { useEffect, useState } from "react";
import { useChartStore } from "../store/chartStore";
import type { Timeframe } from "../types";

export const MAX_CANDLE_WINDOW = 15_000;
export const HISTORY_PAGE_SIZE = 300;

export type CandleWindow = {
  timeframe: Timeframe;
  limit: number;
  startIndex: number | null;
  at: string | null;
};

export function parseChartTime(value: string): string | null {
  const cleaned = value.trim();
  const input = /^\d{4}-\d\d-\d\d$/.test(cleaned) ? cleaned + "T00:00:00Z"
    : /^\d{4}-\d\d-\d\dT\d\d:\d\d(?::\d\d)?$/.test(cleaned) ? cleaned + "Z" : cleaned;
  if (!/^\d{4}-\d\d-\d\dT\d\d:\d\d/.test(input)) return null;
  const timestamp = Date.parse(input);
  return Number.isFinite(timestamp) ? new Date(timestamp).toISOString().replace(/(?:\.000)?Z$/, "+00:00") : null;
}

export function readCandleWindow(search: string, defaults: Pick<CandleWindow, "timeframe" | "limit">): CandleWindow {
  const params = new URLSearchParams(search);
  const timeframe = params.get("tf")?.toUpperCase();
  const limit = params.get("limit");
  const at = parseChartTime(params.get("at") ?? "");
  const index = params.get("start");
  const candidate = index !== null && /^\d+$/.test(index) ? Number(index) : NaN;
  return {
    timeframe: timeframe === "M5" || timeframe === "M15" || timeframe === "H1" ? timeframe : defaults.timeframe,
    limit: limit && /^\d+$/.test(limit) ? Math.min(MAX_CANDLE_WINDOW, Math.max(50, Number(limit))) : defaults.limit,
    startIndex: at || !Number.isSafeInteger(candidate) ? null : candidate,
    at,
  };
}

export function writeCandleWindow(search: string, value: CandleWindow): string {
  const params = new URLSearchParams(search);
  params.set("tf", value.timeframe);
  params.set("limit", String(value.limit));
  if (value.at) params.set("at", new Date(value.at).toISOString());
  else params.delete("at");
  if (value.startIndex !== null && !value.at) params.set("start", String(value.startIndex));
  else params.delete("start");
  return "?" + params.toString();
}

export function useCandleWindow() {
  const [defaults] = useState(() => {
    const { timeframe, limit } = useChartStore.getState();
    return { timeframe, limit };
  });
  const [value, setValue] = useState(() => readCandleWindow(window.location.search, defaults));

  useEffect(() => {
    const onPopState = () => setValue(readCandleWindow(window.location.search, defaults));
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, [defaults]);

  useEffect(() => {
    const chart = useChartStore.getState();
    if (chart.timeframe !== value.timeframe) chart.setTimeframe(value.timeframe);
    if (chart.limit !== value.limit) chart.setLimit(value.limit);
    if (chart.startIndex !== value.startIndex) chart.setStartIndex(value.startIndex);
  }, [value]);

  function update(patch: Partial<CandleWindow>, replace = false) {
    const next = { ...value, ...patch };
    const search = writeCandleWindow(window.location.search, next);
    if (search !== window.location.search) {
      const path = window.location.pathname + search + window.location.hash;
      if (replace) window.history.replaceState(window.history.state, "", path);
      else window.history.pushState(window.history.state, "", path);
    }
    setValue(next);
  }

  return { value, update };
}
