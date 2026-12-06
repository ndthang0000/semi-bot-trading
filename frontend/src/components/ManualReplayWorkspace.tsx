import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import {
  changeManualReplay, downloadManualReplayReport, readManualReplay, readManualReplayChart, startManualReplay,
  type ManualReplayAction, type ManualReplaySession, type ReplayVolume,
} from "../api/manualReplay";
import { useChartStore } from "../store/chartStore";
import { HISTORY_PAGE_SIZE, parseChartTime } from "../lib/candleWindow";
import type { Timeframe } from "../types";
import { ContextStrip } from "./ContextStrip";
import { TradingChart } from "./TradingChart";

type Pick = { kind: "add"; direction: "long" | "short" } | { kind: "move"; line_id: string };

const storageKey = "semi-bot-manual-replay";
const button = "h-8 rounded border border-ink-700 bg-ink-850 px-2 text-xs hover:border-cyan-400 disabled:cursor-not-allowed disabled:opacity-40";
const input = "h-8 rounded border border-ink-700 bg-ink-950 px-2 text-xs text-slate-100";

export function ManualReplayWorkspace({ onExit }: { onExit: () => void }) {
  const [savedId, setSavedId] = useState(() => window.localStorage.getItem(storageKey));
  const saved = useQuery({
    queryKey: ["manual-line-replay", savedId],
    queryFn: () => readManualReplay(savedId!),
    enabled: Boolean(savedId),
    refetchOnWindowFocus: false,
    retry: false,
  });
  const [session, setSession] = useState<ManualReplaySession | null>(null);
  const [start, setStart] = useState(() => {
    const value = parseChartTime(new URLSearchParams(window.location.search).get("at") ?? "");
    return value ? new Date(value).toISOString().slice(0, 16) : "";
  });
  const [timeframe, setTimeframe] = useState<Timeframe>("H1");
  const [limit, setLimit] = useState(300);
  const [history, setHistory] = useState({ key: "", limit: 0 });
  const [volume, setVolume] = useState<ReplayVolume | null>(null);
  const [reviewAt, setReviewAt] = useState<string | null>(null);
  const [pick, setPick] = useState<Pick | null>(null);
  const [editId, setEditId] = useState("");
  const [reason, setReason] = useState("");
  const [hours, setHours] = useState("4");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const showEma = useChartStore((state) => state.showEma);
  const showStructure = useChartStore((state) => state.showStructure);
  const setShowEma = useChartStore((state) => state.setShowEma);
  const setShowStructure = useChartStore((state) => state.setShowStructure);
  const setShowVolumeProfiles = useChartStore((state) => state.setShowVolumeProfiles);
  const setSelected = useChartStore((state) => state.setSelected);
  const active = session ?? saved.data;
  const selected = useChartStore((state) => state.selected);
  const visibleAt = reviewAt ?? active?.cursor_at;
  const viewIdentity = JSON.stringify([active?.id, timeframe, limit]);
  const chartLimit = history.key === viewIdentity ? history.limit : limit;
  const chart = useQuery({
    queryKey: ["manual-line-replay-chart", active?.id, active?.cursor_at, active?.finished, timeframe, chartLimit, volume, reviewAt],
    queryFn: () => readManualReplayChart(active!.id, timeframe, chartLimit, volume, reviewAt),
    enabled: Boolean(active),
    retry: false,
    placeholderData: (previous, previousQuery) =>
      previous && visibleAt && previousQuery?.queryKey[1] === active?.id
      && previous.payload.timeframe === timeframe && (previous.payload.replay?.as_of ?? "") <= visibleAt
        ? previous : undefined,
  });
  const chartAtCursor = Boolean(chart.data && chart.data.payload.replay?.as_of === visibleAt);
  const ready = chartAtCursor && !busy && !chart.isPlaceholderData;
  const canLoadOlder = ready && Boolean(chart.data?.payload.range?.has_older) && chartLimit < 1500;
  const loadOlder = () => {
    if (canLoadOlder && !chart.isFetching && !pick) {
      setHistory({ key: viewIdentity, limit: Math.min(1500, chartLimit + HISTORY_PAGE_SIZE) });
    }
  };
  const visibleTrades = reviewAt ? chart.data?.payload.layers.trades : active?.trades;
  const visibleLines = reviewAt ? chart.data?.payload.layers.replay_lines : active?.lines;
  const editable = ready && !active?.finished;
  const workingLines = active?.lines.filter((line) => ["armed", "triggered", "pending"].includes(line.state)) ?? [];
  const editLine = workingLines.find((line) => line.id === editId);
  const canMove = editable && editLine?.state === "armed";
  const savedFinished = active?.finished && active.run_id;

  useEffect(() => {
    setSelected(null);
    useChartStore.getState().setAddEntityKind(null);
    return () => setSelected(null);
  }, [active?.id, setSelected]);

  useEffect(() => {
    if (selected?.kind !== "trade") return;
    const latest = visibleTrades?.find((trade) => trade.id === selected.entity.id);
    if (latest !== selected.entity) setSelected(latest ? { kind: "trade", entity: latest } : null);
  }, [visibleTrades, selected, setSelected]);

  useEffect(() => {
    if (!pick) return;
    const cancelPick = (event: KeyboardEvent) => {
      if (event.key === "Escape") setPick(null);
    };
    window.addEventListener("keydown", cancelPick);
    return () => window.removeEventListener("keydown", cancelPick);
  }, [pick]);

  async function request(operation: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await operation();
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : String(failure));
    } finally {
      setBusy(false);
    }
  }

  function act(action: ManualReplayAction) {
    if (!active || busy || active.finished || !ready) return;
    void request(async () => {
      setSession(await changeManualReplay(active, action));
      setPick(null);
      if (!["next", "finish"].includes(action.kind)) setReason("");
    });
  }

  function beginSession() {
    if (busy || !start) return;
    void request(async () => {
      const created = await startManualReplay(new Date(start + ":00Z").toISOString());
      window.localStorage.setItem(storageKey, created.id);
      setSavedId(null);
      setSession(created);
    });
  }

  function resetView() {
    window.localStorage.removeItem(storageKey);
    setSavedId(null);
    setSession(null);
    setReviewAt(null);
    setReason("");
    setEditId("");
    setPick(null);
    setError(null);
  }

  const payload = chart.data && active && {
    ...chart.data.payload,
    replay: { ...chart.data.payload.replay!, backtest_run_id: active.id, manual_session: true },
    layers: { ...chart.data.payload.layers, trades: chartAtCursor ? visibleTrades ?? [] : [],
      replay_lines: chartAtCursor ? visibleLines ?? [] : [] },
  };

  return (
    <div className="flex h-full min-h-0 flex-col overflow-auto bg-ink-950 text-slate-100">
      <header className="flex flex-wrap items-center gap-2 border-b border-ink-700 bg-ink-900 px-3 py-2">
        <button type="button" className={button} onClick={onExit}>← Replay</button>
        <strong className="text-sm text-cyan-200">Manual Line Replay</strong>
        {active ? <>
          <span className="text-xs tabular-nums text-slate-300">{active.symbol} · {utcLabel(visibleAt ?? active.cursor_at)}</span>
          {active.finished ? <>
            <button type="button" className={button} disabled={!ready || !chart.data?.previous_at}
              onClick={() => setReviewAt(chart.data?.previous_at ?? null)}>← Previous M15</button>
            <button type="button" className={button} disabled={!ready || !chart.data?.next_at}
              onClick={() => {
                const next = chart.data?.next_at;
                if (next) setReviewAt(next === active.cursor_at ? null : next);
              }}>Next M15 →</button>
          </> : <>
            <button type="button" className={button} disabled={!editable} onClick={() => act({ kind: "next" })}>Next M15 →</button>
            <button type="button" className={button} disabled={!editable} onClick={() => act({ kind: "finish" })}>Kết thúc và lưu</button>
          </>}
          {savedFinished ? <button type="button" className={button} disabled={busy}
            onClick={() => void request(() => downloadManualReplayReport(active.id))}>Tải báo cáo HTML</button> : null}
          {active.finished ? <button type="button" className={button} disabled={busy} onClick={resetView}>Phiên mới</button> : null}
          {!active.finished ? <button type="button" className={button} disabled={busy}
            onClick={() => void request(async () => setSession(await readManualReplay(active.id)))}>Tải lại phiên</button> : null}
        </> : <>
          <label className="flex items-center gap-2 text-xs text-slate-300">
            Bắt đầu (UTC)
            <input className={input} type="datetime-local" value={start} onChange={(event) => setStart(event.target.value)} />
          </label>
          <button type="button" className={button} disabled={busy || saved.isFetching || !start} onClick={beginSession}>Bắt đầu</button>
          {saved.isError ? <button type="button" className={button} onClick={resetView}>Mở phiên mới</button> : null}
        </>}
      </header>
      {active ? (
        <div className="flex flex-wrap items-center gap-2 border-b border-ink-700 bg-ink-900 px-3 py-2">
          <label className="text-xs" htmlFor="manual-replay-timeframe">Chart</label>
          <select id="manual-replay-timeframe" className={input} value={timeframe} onChange={(event) => setTimeframe(event.target.value as Timeframe)}>
            <option>H1</option><option>M15</option><option>M5</option>
          </select>
          <select aria-label="Số nến trên chart" className={input} value={limit} onChange={(event) => setLimit(Number(event.target.value))}>
            <option value={150}>150 nến</option><option value={300}>300 nến</option><option value={600}>600 nến</option>
          </select>
          <button type="button" className={button} aria-pressed={showStructure} onClick={() => setShowStructure(!showStructure)}>Swing</button>
          <button type="button" className={button} aria-pressed={showEma} onClick={() => setShowEma(!showEma)}>EMA</button>
          <select aria-label="Volume Profile" className={input} value={volume ?? ""} onChange={(event) => {
            setVolume((event.target.value || null) as ReplayVolume | null);
            if (event.target.value) setShowVolumeProfiles(true);
          }}>
            <option value="">Volume Profile</option><option value="prev">VP phiên trước</option><option value="today">VP phiên hiện tại</option>
          </select>
          {!active.finished ? <>
            <button type="button" className={button + " text-emerald-300"} disabled={!editable}
              aria-pressed={pick?.kind === "add" && pick.direction === "long"}
              onClick={() => setPick({ kind: "add", direction: "long" })}>+ LONG</button>
            <button type="button" className={button + " text-rose-300"} disabled={!editable}
              aria-pressed={pick?.kind === "add" && pick.direction === "short"}
              onClick={() => setPick({ kind: "add", direction: "short" })}>+ SHORT</button>
            <input aria-label="Lý do" placeholder="Lý do (tuỳ chọn)" maxLength={300} className={input + " w-36 sm:w-44"}
              value={reason} onChange={(event) => setReason(event.target.value)} />
            {workingLines.length ? <>
              <select aria-label="Line để chỉnh" className={input} value={editLine ? editId : ""}
                onChange={(event) => { setEditId(event.target.value); setPick(null); }}>
                <option value="">Chọn Line</option>
                {workingLines.map((line) => <option key={line.id} value={line.id}>
                  {line.direction.toUpperCase()} {line.price.toFixed(2)} · {line.state}
                </option>)}
              </select>
              <button type="button" className={button} disabled={!canMove || !editLine}
                onClick={() => editLine && setPick({ kind: "move", line_id: editLine.id })}>Dời Line</button>
              <input className={input + " w-14"} type="number" aria-label="Số giờ gia hạn" min="0.25" max="168" step="0.25"
                value={hours} onChange={(event) => setHours(event.target.value)} />
              <button type="button" className={button} disabled={!canMove || !(Number(hours) > 0 && Number(hours) <= 168)}
                onClick={() => editLine && act({ kind: "extend", line_id: editLine.id, hours: Number(hours), reason })}>Gia hạn (giờ)</button>
              <button type="button" className={button} disabled={!editable || !editLine}
                onClick={() => editLine && act({ kind: "cancel", line_id: editLine.id, reason })}>Hủy Line</button>
            </> : null}
          </> : null}
        </div>
      ) : null}
      {pick && editable ? <div className="flex items-center gap-2 px-3 py-1 text-xs text-cyan-200">
        {pick.kind === "move" ? "Chọn giá mới trên chart." : "Chọn giá " + pick.direction.toUpperCase() + " trên chart."}
        <button type="button" className={button} onClick={() => setPick(null)}>ESC</button>
      </div> : null}
      {error || saved.error || chart.error ? <div role="alert" className="px-3 py-2 text-xs text-rose-300">
        {error ?? saved.error?.message ?? chart.error?.message}
      </div> : null}
      {chart.data?.volume_error ? <div className="px-3 py-1 text-xs text-amber-300">{chart.data.volume_error}</div> : null}
      {!active && !saved.isFetching ? <p className="px-4 py-4 text-sm text-slate-300">Chọn một mốc UTC để bắt đầu từ nến M15 đã đóng gần nhất.</p> : null}
      {payload ? <>
        <ContextStrip payload={payload} />
        <main className="grid min-h-[560px] flex-1 grid-cols-1 lg:grid-cols-[minmax(0,1fr)_280px]">
          <div className="relative min-h-[420px]">
            <TradingChart payload={payload} drawings={chart.data?.drawings} onReplayLineSelect={setEditId}
              viewIdentity={viewIdentity} onLoadOlder={canLoadOlder ? loadOlder : undefined}
              onReplayPricePick={editable && pick ? (price) => {
                const rounded = Math.round(price * 1000) / 1000;
                if (rounded > 0) act({ ...pick, price: rounded, reason });
              } : undefined} />
            {chartAtCursor && chart.isPlaceholderData && chartLimit > limit ? (
              <div role="status" className="pointer-events-none absolute left-3 top-3 z-50 rounded bg-ink-950 px-2 py-1 text-xs text-cyan-200">Đang tải nến cũ…</div>
            ) : null}
          </div>
          <aside className="max-h-44 overflow-auto border-t border-ink-700 bg-ink-900 p-3 lg:max-h-none lg:border-l lg:border-t-0">
            <h2 className="text-sm font-semibold">Lệnh mô phỏng</h2>
            {reviewAt ? null : <p className="my-2 text-xs tabular-nums text-slate-300">
              {active.closed_count} đã đóng · {active.total_r.toFixed(2)}R
              {active.pending_at_end ? " · 1 Limit chờ" : ""}{active.open_at_end ? " · 1 vị thế mở" : ""}
            </p>}
            {active.finished && active.run_id ? <p className="mb-2 break-all font-mono text-[10px] text-cyan-200">{active.run_id}</p> : null}
            {visibleTrades?.slice().reverse().map((trade) => (
              <button type="button" key={trade.id} className={button + " mb-1 flex w-full items-center justify-between gap-2"}
                onClick={() => setSelected({ kind: "trade", entity: trade })}>
                <span>{trade.side.toUpperCase()} {trade.entry_price?.toFixed(2)}</span>
                <span>{trade.pnl_r === null ? trade.status : trade.pnl_r.toFixed(2) + "R"}</span>
              </button>
            ))}
          </aside>
        </main>
      </> : active ? <p className="px-4 py-4 text-sm text-slate-400">Đang tải chart tại mốc Replay…</p> : null}
    </div>
  );
}

function utcLabel(timestamp: string) {
  return new Date(timestamp).toISOString().slice(0, 16).replace("T", " ") + " UTC";
}
