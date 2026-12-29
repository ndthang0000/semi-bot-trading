import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useChartTimeframeHotkey } from "../lib/appHotkeys";
import { HISTORY_PAGE_SIZE, MAX_CANDLE_WINDOW, useCandleWindow } from "../lib/candleWindow";
import { fetchChartPayload, fetchReplayLineRuns, fetchReplayTimeline, fetchSpreadSummary } from "../api/chart";
import { fetchAccountLabels } from "../api/accounts";
import { fetchChartDrawings } from "../api/chartDrawings";
import { ContextStrip } from "../components/ContextStrip";
import { Inspector } from "../components/Inspector";
import { useNavigationStore } from "../store/navigationStore";
import { useAnalystPanel } from "../components/AnalystPanel";
import { ManualReplayWorkspace } from "../components/ManualReplayWorkspace";
import { ReplayControls } from "../components/ReplayControls";
import { TopBar } from "../components/TopBar";
import { TradingChart } from "../components/TradingChart";
import { MobileBottomSheet } from "../components/mobile/MobileBottomSheet";
import type { NewsResponse } from "../api/chart";
import { useChartStore } from "../store/chartStore";
import { useQuickOrderStore } from "../store/quickOrderStore";
import { canOpenQuickOrder } from "../lib/quickOrderConfig";
import type { ChartPayload, PriceZone } from "../types";

type ChartPageProps = {
  newsData?: NewsResponse | null;
};

export function ChartPage(props: ChartPageProps) {
  const [practice, setPractice] = useState<{ startAt?: string } | null>(
    () => new URLSearchParams(window.location.search).get("practice") === "1" ? {} : null,
  );
  function openPractice(value: { startAt?: string } | null) {
    const url = new URL(window.location.href);
    if (value) url.searchParams.set("practice", "1");
    else url.searchParams.delete("practice");
    window.history.replaceState(window.history.state, "", url);
    setPractice(value);
  }
  if (practice) {
    return <ManualReplayWorkspace startAt={practice.startAt} onExit={() => openPractice(null)} />;
  }
  return <StandardChartPage {...props} onManualReplay={(startAt) => openPractice({ startAt })} />;
}

function StandardChartPage({ newsData, onManualReplay }: ChartPageProps & { onManualReplay: (startAt?: string) => void }) {
  const queryClient = useQueryClient();
  const mode = window.location.pathname === "/replay-chart" ? "replay" : "dashboard";
  const isReplayRoute = mode === "replay";
  const symbol = useChartStore((state) => state.symbol);
  const candleWindow = useCandleWindow();
  const { timeframe, limit, startIndex, at } = candleWindow.value;
  useChartTimeframeHotkey(timeframe, (value) => candleWindow.update({ timeframe: value }));
  const windowKey = JSON.stringify([mode, symbol, timeframe, limit, startIndex, at]);
  const [history, setHistory] = useState({ key: "", extra: 0, replayStart: null as string | null });
  const extra = history.key === windowKey ? history.extra : 0;
  const effectiveLimit = Math.min(MAX_CANDLE_WINDOW, limit + extra);
  const effectiveIndex = startIndex === null ? null : Math.max(0, startIndex - extra);
  const [pagingKey, setPagingKey] = useState<string | null>(null);
  const [pagingError, setPagingError] = useState<{ key: string; message: string } | null>(null);
  const requestedPage = useRef<string | null>(null);
  const currentWindow = useRef(windowKey);
  currentWindow.current = windowKey;
  const activeZonesOnly = useChartStore((state) => state.activeZonesOnly);
  const selectedPlaybooks = useChartStore((state) => state.selectedPlaybooks);
  const autoRefreshEnabled = useChartStore((state) => state.autoRefreshEnabled);
  const selected = useChartStore((state) => state.selected);
  const [replayPlaying, setReplayPlaying] = useState(false);
  const [pickPracticeStart, setPickPracticeStart] = useState(false);
  const [replaySpeedSeconds, setReplaySpeedSeconds] = useState(1);
  const [replayPosition, setReplayPosition] = useState({ key: "", index: 0 });
  const replayIndex = replayPosition.key === windowKey ? replayPosition.index : 0;
  const [preferredReplayRun, setPreferredReplayRun] = useState(
    () => new URLSearchParams(window.location.search).get("replay_run_id") ?? undefined,
  );
  const replayRunsQuery = useQuery({
    queryKey: ["replay-line-runs", symbol],
    queryFn: () => fetchReplayLineRuns(symbol),
    enabled: isReplayRoute,
  });
  const replayRuns = replayRunsQuery.data ?? [];
  const replayRunId = isReplayRoute && selectedPlaybooks.includes("line_reaction_v1")
    ? (preferredReplayRun === "" ? null : replayRuns.find((run) => run.id === preferredReplayRun)?.id ?? replayRuns[0]?.id ?? null)
    : null;
  const [mobileInspectorOpen, setMobileInspectorOpen] = useState(false);
  const [mobileInspectorExpanded, setMobileInspectorExpanded] = useState(false);
  const recoveryRequested = useNavigationStore(state => state.recoveryRequested);
  useEffect(() => {
    if (!recoveryRequested || isReplayRoute) return;
    useNavigationStore.setState({ recoveryRequested: false });
    const chart = useChartStore.getState();
    if (!chart.selectedPlaybooks.includes("m15_recovery_v1")) chart.toggleSelectedPlaybook("m15_recovery_v1", true);
    chart.setInspectorTab("recovery");
    if (window.innerWidth < 1024) setMobileInspectorOpen(true);
  }, [recoveryRequested, isReplayRoute]);
  const autoRefreshActive = !isReplayRoute && autoRefreshEnabled && startIndex === null && !at;

  const timelineQuery = useQuery({
    queryKey: ["replay-timeline", symbol, timeframe, limit, startIndex, at],
    queryFn: () => fetchReplayTimeline({ symbol, timeframe, limit, startIndex, at }),
    staleTime: 60_000,
    enabled: isReplayRoute,
  });
  const replayTimes = timelineQuery.data?.times ?? [];
  const replayAt = isReplayRoute ? replayTimes[replayIndex] ?? null : null;
  const replayStart = isReplayRoute
    ? (history.key === windowKey ? history.replayStart : null) ?? timelineQuery.data?.start ?? null
    : null;

  const chartFrameKey = JSON.stringify([windowKey, activeZonesOnly, selectedPlaybooks, replayAt, replayRunId]);
  const lastChart = useRef<{ frameKey: string; limit: number; payload: ChartPayload } | null>(null);
  const chartQuery = useQuery({
    queryKey: ["chart", windowKey, effectiveLimit, effectiveIndex, activeZonesOnly, selectedPlaybooks, replayStart, replayAt, replayRunId],
    queryFn: () => fetchChartPayload({
      symbol, timeframe, limit: effectiveLimit, startIndex: isReplayRoute ? null : effectiveIndex,
      activeZonesOnly, selectedPlaybooks, replayStart, replayAt, replayRunId,
      end: isReplayRoute ? null : at,
    }),
    placeholderData: (previous, priorQuery) => {
      if (!previous || priorQuery?.queryKey[1] !== windowKey) return undefined;
      if (!isReplayRoute) return previous;
      return (previous.replay?.backtest_run_id ?? null) === replayRunId && replayAt &&
        previous.replay && previous.replay.as_of <= replayAt ? previous : undefined;
    },
    refetchInterval: autoRefreshActive ? 60_000 : false,
    refetchIntervalInBackground: false,
    refetchOnReconnect: autoRefreshActive,
    refetchOnWindowFocus: autoRefreshActive,
    staleTime: 10_000,
    enabled: !isReplayRoute || (replayStart !== null && replayAt !== null),
  });

  useEffect(() => {
    if (chartQuery.data && !chartQuery.isPlaceholderData && !chartQuery.isError) {
      lastChart.current = { frameKey: chartFrameKey, limit: effectiveLimit, payload: chartQuery.data };
    }
  }, [chartFrameKey, chartQuery.data, chartQuery.isError, chartQuery.isPlaceholderData, effectiveLimit]);

  const quickOrderAvailable = canOpenQuickOrder(selectedPlaybooks, !isReplayRoute && !at && startIndex === null);
  useEffect(() => {
    if (!quickOrderAvailable) useQuickOrderStore.getState().setOpen(false);
  }, [quickOrderAvailable]);

  const cachedChart = lastChart.current;
  const canKeepHistoryFrame = cachedChart?.frameKey === chartFrameKey && cachedChart.limit < effectiveLimit;
  const failedHistory = chartQuery.isError && canKeepHistoryFrame;
  const chartPayload = chartQuery.data ?? (canKeepHistoryFrame ? cachedChart.payload : undefined);
  const aiActive = useChartStore(state => state.inspectorTab === "analyst");
  const ai = useAnalystPanel(aiActive && (!isReplayRoute || !!chartPayload?.replay), chartPayload, (stamp) => {
    const end = new Date(Date.parse(stamp)-900000).toISOString().replace(".000Z","+00:00");
    candleWindow.update({at:end, timeframe:"M15", startIndex:null});
    setMobileInspectorOpen(false);
  }, () => setMobileInspectorOpen(false));

  useEffect(() => {
    if (!replayRunId || selected?.kind !== "trade" || chartQuery.data?.replay?.backtest_run_id !== replayRunId) return;
    const current = chartQuery.data.layers.trades.find((trade) => trade.id === selected.entity.id);
    if (current !== selected.entity) useChartStore.getState().setSelected(current ? { kind: "trade", entity: current } : null);
  }, [chartQuery.data, replayRunId, selected]);

  const accountsQuery = useQuery({
    queryKey: ["account-labels"],
    queryFn: fetchAccountLabels,
    refetchInterval: isReplayRoute ? false : 30_000,
    staleTime: 15_000,
  });

  const drawingsQuery = useQuery({
    queryKey: ["chart-drawings", symbol, timeframe],
    queryFn: () => fetchChartDrawings(symbol, timeframe),
    staleTime: 10_000,
    refetchInterval: autoRefreshActive ? 60_000 : false,
    enabled: !isReplayRoute,
  });

  const canLoadOlder = Boolean(!failedHistory && chartQuery.data?.range.has_older && effectiveLimit < MAX_CANDLE_WINDOW
    && (isReplayRoute || effectiveIndex === null || effectiveIndex > 0));
  const loadOlder = async () => {
    const first = chartQuery.data?.range.start;
    if (!first || !canLoadOlder || chartQuery.isFetching) return;
    const request = JSON.stringify([windowKey, first]);
    if (requestedPage.current === request) return;
    requestedPage.current = request;
    setPagingError(null);
    const count = Math.min(HISTORY_PAGE_SIZE, MAX_CANDLE_WINDOW - effectiveLimit,
      isReplayRoute ? HISTORY_PAGE_SIZE : effectiveIndex ?? HISTORY_PAGE_SIZE);
    if (!isReplayRoute) {
      setHistory({ key: windowKey, extra: extra + count, replayStart: null });
      return;
    }
    setPagingKey(windowKey);
    try {
      const past = await fetchReplayTimeline({ symbol, timeframe, limit: count, startIndex: null, before: first });
      if (currentWindow.current === windowKey && past.start && past.count) {
        setHistory({ key: windowKey, extra: extra + past.count, replayStart: past.start });
      }
    } catch (error) {
      if (currentWindow.current === windowKey) {
        requestedPage.current = null;
        setPagingError({ key: windowKey, message: error instanceof Error ? error.message : String(error) });
      }
    } finally {
      if (currentWindow.current === windowKey) setPagingKey(null);
    }
  };

  const refreshChart = useCallback(() => {
    void chartQuery.refetch();
  }, [chartQuery.refetch]);

  useEffect(() => {
    if (!autoRefreshActive) return;
    const refreshWhenVisible = () => {
      if (document.visibilityState === "visible") void chartQuery.refetch();
    };
    document.addEventListener("visibilitychange", refreshWhenVisible);
    window.addEventListener("pageshow", refreshWhenVisible);
    return () => {
      document.removeEventListener("visibilitychange", refreshWhenVisible);
      window.removeEventListener("pageshow", refreshWhenVisible);
    };
  }, [autoRefreshActive, chartQuery.refetch]);

  const handleZonePersisted = useCallback(
    (zone: PriceZone) => {
      queryClient.setQueriesData<ChartPayload>({ queryKey: ["chart"] }, (current) => {
        if (!current) return current;
        let replaced = false;
        const zones = current.layers.zones.map((existing) => {
          if (existing.id !== zone.id) return existing;
          replaced = true;
          return zone;
        });
        if (!replaced) return current;
        return {
          ...current,
          layers: {
            ...current.layers,
            zones,
          },
        };
      });
      void chartQuery.refetch();
    },
    [chartQuery.refetch, queryClient],
  );

  const spreadQuery = useQuery({
    queryKey: ["spread", symbol],
    queryFn: () => fetchSpreadSummary(symbol, 24),
    refetchInterval: isReplayRoute ? false : 5_000,
    refetchIntervalInBackground: false,
    refetchOnReconnect: true,
    refetchOnWindowFocus: true,
    staleTime: 2_000,
    enabled: !isReplayRoute,
  });

  useEffect(() => {
    setReplayPlaying(false);
    setReplayPosition({ key: windowKey, index: 0 });
    requestedPage.current = null;
    setPagingKey(null);
    useChartStore.getState().setAddEntityKind(null);
    useChartStore.getState().setSelected(null);
  }, [windowKey]);

  useEffect(() => {
    if (selected) setMobileInspectorOpen(true);
  }, [selected]);

  useEffect(() => {
    if (!isReplayRoute || !replayPlaying || replayTimes.length === 0) return;
    const intervalId = window.setInterval(() => {
      setReplayPosition((position) => {
        const current = position.key === windowKey ? position.index : 0;
        if (current >= replayTimes.length - 1) {
          setReplayPlaying(false);
          return position;
        }
        return { key: windowKey, index: current + 1 };
      });
    }, replaySpeedSeconds * 1000);
    return () => window.clearInterval(intervalId);
  }, [isReplayRoute, replayPlaying, replaySpeedSeconds, replayTimes.length, windowKey]);

  const stepReplay = (delta: number) => {
    setReplayPlaying(false);
    setReplayPosition((position) => ({
      key: windowKey,
      index: clamp((position.key === windowKey ? position.index : 0) + delta, 0, Math.max(replayTimes.length - 1, 0)),
    }));
  };

  const replayControls = useMemo(
    () => ({
      isPlaying: replayPlaying,
      speedSeconds: replaySpeedSeconds,
      timeline: timelineQuery.data,
      currentIndex: replayIndex,
    }),
    [replayIndex, replayPlaying, replaySpeedSeconds, timelineQuery.data],
  );

  const firstCandle = chartPayload?.layers.candles[0];
  const lastCandle = chartPayload?.layers.candles.at(-1);
  const priceChangePercent = firstCandle && lastCandle && firstCandle.open !== 0
    ? ((lastCandle.close - firstCandle.open) / firstCandle.open) * 100
    : null;
  const accountLabels = useMemo(
    () => Array.from(new Set([
      ...(accountsQuery.data ?? []),
      ...(chartPayload?.layers.trades.map((trade) => trade.account_label).filter(Boolean) ?? []),
    ])).sort((left, right) => left.localeCompare(right)),
    [accountsQuery.data, chartPayload?.layers.trades],
  );

  return (
    <div className="grid h-full min-h-0 grid-cols-1 grid-rows-[auto_minmax(0,1fr)] overflow-hidden bg-ink-950 pb-[calc(3.75rem+env(safe-area-inset-bottom))] text-slate-100 lg:pb-0">
      <TopBar
        accountLabels={accountLabels}
        currentPrice={lastCandle?.close ?? null}
        mode={mode}
        isFetching={chartQuery.isFetching || timelineQuery.isFetching}
        onOpenInspector={() => setMobileInspectorOpen(true)}
        onRefresh={refreshChart}
        priceChangePercent={priceChangePercent}
        newsData={newsData}
        candleWindow={candleWindow.value}
        onCandleWindowChange={candleWindow.update}
        onPracticeStart={!isReplayRoute ? () => setPickPracticeStart((current) => !current) : undefined}
      />
      <main className="grid min-h-0 grid-cols-1 lg:grid-cols-[minmax(0,1fr)_340px]">
        <section className={`grid min-h-0 grid-cols-1 ${isReplayRoute ? "grid-rows-[auto_auto_minmax(0,1fr)]" : "grid-rows-[auto_minmax(0,1fr)]"}`}>
          <ContextStrip payload={chartPayload} onContextUpdated={() => chartQuery.refetch()} />
          {isReplayRoute ? (
            <ReplayControls
              {...replayControls}
              lineRuns={selectedPlaybooks.includes("line_reaction_v1") ? replayRuns : []}
              lineRunId={replayRunId}
              onLineRunChange={(id) => {
                setReplayPlaying(false);
                setPreferredReplayRun(id);
                const url = new URL(window.location.href);
                url.searchParams.set("replay_run_id", id);
                window.history.replaceState(window.history.state, "", url);
                useChartStore.getState().setSelected(null);
              }}
              onPlayingChange={setReplayPlaying}
              onSpeedChange={setReplaySpeedSeconds}
              onStep={stepReplay}
              onManualReplay={() => {
                setReplayPlaying(false);
                setPickPracticeStart((current) => !current);
              }}
            />
          ) : null}
          {chartQuery.isError && !chartPayload ? (
            <div className="grid place-items-center bg-ink-950">
              <div className="flex max-w-md items-start gap-3 rounded-md border border-rose-500/40 bg-rose-500/10 p-4 text-sm text-rose-100">
                <AlertTriangle className="mt-0.5 shrink-0" size={18} />
                <span>{chartQuery.error.message}</span>
              </div>
            </div>
          ) : chartPayload ? (
            <div className="relative min-h-0">
            {pickPracticeStart ? <div className="absolute left-2 top-2 z-[70] flex flex-wrap items-center gap-2 rounded border border-cyan-600 bg-ink-950 px-2 py-1 text-xs">
              <span>Click a candle to start Practice</span>
              <button type="button" className="rounded bg-cyan-700 px-2 py-1" onClick={() => onManualReplay()}>Select date or resume</button>
              <button type="button" className="px-2 py-1" onClick={() => setPickPracticeStart(false)}>Cancel</button>
            </div> : null}
            <TradingChart
              illustration={ai.overlay}
              payload={chartPayload}
              onReplayStartPick={pickPracticeStart ? (candle) => {
                const minutes = timeframe === "H1" ? 60 : timeframe === "M15" ? 15 : 5;
                onManualReplay(candle.close_time ?? new Date(Date.parse(candle.time) + minutes * 60_000).toISOString());
              } : undefined}
              viewIdentity={windowKey}
              onLoadOlder={canLoadOlder ? loadOlder : undefined}
              drawings={drawingsQuery.data ?? []}
              spread={spreadQuery.data ?? null}
              newsData={newsData}
              onEntityCreated={refreshChart}
              onZonePersisted={handleZonePersisted}
              onDrawingsChanged={() => void drawingsQuery.refetch()}
            />
            {ai.overlayHistorical && <span className="pointer-events-none absolute bottom-10 left-3 z-40 rounded-md bg-ink-950 px-2 py-1 text-xs text-amber-300">
              AI · Minh họa lịch sử
            </span>}
            {pagingKey === windowKey || (canKeepHistoryFrame && chartQuery.isFetching)
              || (extra > 0 && chartQuery.isPlaceholderData) ? (
              <div role="status" className="pointer-events-none absolute left-3 top-3 z-50 rounded border border-ink-700 bg-ink-950 px-2 py-1 text-xs text-cyan-200">Đang tải nến cũ…</div>
            ) : failedHistory ? (
              <button type="button" disabled={chartQuery.isFetching}
                onClick={() => void chartQuery.refetch()} title={chartQuery.error?.message}
                className="absolute left-3 top-3 z-50 rounded border border-rose-500/50 bg-ink-950 px-2 py-1 text-xs text-rose-200">
                {chartQuery.isFetching ? "Đang tải nến cũ…" : "Tải lại nến cũ"}
              </button>
            ) : pagingError?.key === windowKey ? (
              <button type="button" onClick={() => void loadOlder()} title={pagingError.message}
                className="absolute left-3 top-3 z-50 rounded border border-rose-500/50 bg-ink-950 px-2 py-1 text-xs text-rose-200">Tải lại nến cũ</button>
            ) : null}
            </div>
          ) : (
            <div className="grid place-items-center bg-ink-950 text-sm text-slate-400">
              {timelineQuery.isError ? timelineQuery.error.message : timelineQuery.data?.count === 0 && isReplayRoute
                ? "Không có nến tại hoặc sau mốc này." : "Loading chart..."}
            </div>
          )}
        </section>
        <div className="hidden min-h-0 lg:block">
          <Inspector isReplay={isReplayRoute} analystPanel={mobileInspectorOpen && window.innerWidth<1024?null:ai.panel} accountLabels={accountLabels} payload={chartPayload} onZoneUpdated={refreshChart} />
        </div>
      </main>
      <MobileBottomSheet
        expanded={mobileInspectorExpanded}
        onExpandedChange={setMobileInspectorExpanded}
        onClose={() => setMobileInspectorOpen(false)}
        open={mobileInspectorOpen}
        title={selected ? `Inspector · ${selected.kind}` : "Inspector"}
      >
        <div className="h-full min-h-[20rem]">
          <Inspector isReplay={isReplayRoute} analystPanel={ai.panel} accountLabels={accountLabels} payload={chartPayload} onZoneUpdated={refreshChart} />
        </div>
      </MobileBottomSheet>
    </div>
  );
}

function clamp(value: number, min: number, max: number): number {
  return Math.min(Math.max(value, min), max);
}
