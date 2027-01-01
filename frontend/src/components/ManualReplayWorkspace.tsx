import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import {
  changeManualReplay, changePracticeDrawing, downloadManualReplayReport, listPracticeSessions, readManualReplay, readManualReplayChart, startManualReplay, upgradePracticePricing,
  type ManualReplayAction, type ManualReplaySession, type ReplayVolume,
} from "../api/manualReplay";
import { useChartStore } from "../store/chartStore";
import { useChartTimeframeHotkey } from "../lib/appHotkeys";
import { HISTORY_PAGE_SIZE, parseChartTime } from "../lib/candleWindow";
import { createRandomUuid } from "../lib/randomUuid";
import type { ChartDrawing, Timeframe } from "../types";
import type { ChartDrawingCreateInput } from "../api/chartDrawings";
import { PracticeLineEditor } from "./PracticeLineEditor";
import { ContextStrip } from "./ContextStrip";
import { TradingChart } from "./TradingChart";

const storageKey = "semi-bot-manual-replay";
const button = "h-8 rounded border border-ink-700 bg-ink-850 px-2 text-xs hover:border-cyan-400 disabled:cursor-not-allowed disabled:opacity-40";
const input = "h-8 rounded border border-ink-700 bg-ink-950 px-2 text-xs text-slate-100";

export function ManualReplayWorkspace({ onExit, startAt }: { onExit: () => void; startAt?: string }) {
  const [savedId, setSavedId] = useState(() => startAt ? null : window.localStorage.getItem(storageKey));
  const saved = useQuery({
    queryKey: ["manual-line-replay", savedId],
    queryFn: () => readManualReplay(savedId!),
    enabled: Boolean(savedId),
    refetchOnWindowFocus: false,
    retry: false,
  });
  const [session, setSession] = useState<ManualReplaySession | null>(null);
  const sessions = useQuery({ queryKey: ["practice-sessions"], queryFn: listPracticeSessions, retry: false });
  const pendingUpgrade = sessions.data?.find(item => item.id === savedId && item.needs_upgrade);
  const [start, setStart] = useState(() => {
    const value = startAt ?? parseChartTime(new URLSearchParams(window.location.search).get("at") ?? "");
    return value ? new Date(value).toISOString().slice(0, 16) : "";
  });
  const [timeframe, setTimeframe] = useState<Timeframe>("H1");
  useChartTimeframeHotkey(timeframe, setTimeframe);
  const [limit, setLimit] = useState(300);
  const [history, setHistory] = useState({ key: "", limit: 0 });
  const [volume, setVolume] = useState<ReplayVolume | null>(null);
  const [reviewAt, setReviewAt] = useState<string | null>(null);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);
  const locked = useRef(false);
  const autoStarted = useRef(false);
  const [editId, setEditId] = useState("");
  const [focusLine, setFocusLine] = useState<{ id: string }>();
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [temporaryMode, setTemporaryMode] = useState(false);
  const [temporaryDrawings, setTemporaryDrawings] = useState<ChartDrawing[]>([]);
  const addEntityKind = useChartStore((state) => state.addEntityKind);
  const setAddEntityKind = useChartStore((state) => state.setAddEntityKind);
  const showEma = useChartStore((state) => state.showEma);
  const showNotes = useChartStore((state) => state.showNotes);
  const showStructure = useChartStore((state) => state.showStructure);
  const setShowEma = useChartStore((state) => state.setShowEma);
  const setShowNotes = useChartStore((state) => state.setShowNotes);
  const setShowStructure = useChartStore((state) => state.setShowStructure);
  const setShowVolumeProfiles = useChartStore((state) => state.setShowVolumeProfiles);
  const setSelected = useChartStore((state) => state.setSelected);
  const active = session ?? saved.data;
  const drawTemporarily = Boolean(active?.finished || temporaryMode);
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
    if (canLoadOlder && !chart.isFetching && !addEntityKind) {
      setHistory({ key: viewIdentity, limit: Math.min(1500, chartLimit + HISTORY_PAGE_SIZE) });
    }
  };
  const visibleTrades = reviewAt ? chart.data?.payload.layers.trades : active?.trades;
  const visibleLines = reviewAt ? chart.data?.payload.layers.replay_lines : active?.lines;
  const editable = ready && !active?.finished;
  const workingLines = active?.lines.filter((line) => ["draft", "armed", "triggered", "pending"].includes(line.state)) ?? [];
  const editLine = workingLines.find((line) => line.id === editId);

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

  async function request<T>(operation: () => Promise<T>): Promise<T> {
    if (locked.current) throw new Error("Practice is busy");
    locked.current = true;
    setBusy(true);
    setError(null);
    try {
      return await operation();
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : String(failure));
      setPlaying(false);
      throw failure;
    } finally {
      locked.current = false;
      setBusy(false);
    }
  }

  function act(action: ManualReplayAction) {
    if (!active || locked.current || active.finished || !ready) return;
    void request(async () => {
      const next = await changeManualReplay(active, action);
      setSession(next);
      if (action.kind === "draft") {
        setEditId(next.lines.find((line) => !active.lines.some((old) => old.id === line.id))?.id ?? "");
      }
      if (action.kind === "cancel") setEditId("");
    }).catch(() => undefined);
  }

  function beginSession(value = start) {
    if (locked.current || !value) return;
    void request(async () => {
      const created = await startManualReplay(new Date(value.length === 16 ? value + ":00Z" : value).toISOString());
      window.localStorage.setItem(storageKey, created.id);
      setSavedId(null);
      setSession(created);
    }).catch(() => undefined);
  }

  useEffect(() => {
    if (startAt && !autoStarted.current) {
      autoStarted.current = true;
      beginSession(startAt);
    }
  }, [startAt]);

  useEffect(() => {
    if (!playing || !editable) return;
    const timer = window.setTimeout(() => act({ kind: "next" }), speed * 1000);
    return () => window.clearTimeout(timer);
  }, [playing, editable, speed, active]);

  useEffect(() => {
    function onPlaybackShortcut(event: KeyboardEvent) {
      if (!active || active.finished || !event.shiftKey || event.ctrlKey || event.altKey || event.metaKey
        || (event.target instanceof HTMLElement && event.target.closest("input, select, textarea, button, [contenteditable]"))) return;
      if (event.key === "ArrowDown") {
        event.preventDefault();
        setAddEntityKind(null);
        setPlaying(!playing);
      } else if (event.key === "ArrowRight" && !playing) {
        event.preventDefault();
        act({ kind: "next" });
      }
    }
    window.addEventListener("keydown", onPlaybackShortcut);
    return () => window.removeEventListener("keydown", onPlaybackShortcut);
  }, [active, ready, playing, setAddEntityKind]);

  async function savePracticeDrawing(drawing: ChartDrawingCreateInput | null, id: string | null = null) {
    if (!active || !editable || playing) throw new Error("Pause Practice before editing drawings.");
    return request(async () => {
      const result = await changePracticeDrawing(active, id, drawing);
      setSession({ ...active, revision: result.revision });
      await chart.refetch();
      return result.drawing;
    });
  }

  async function createDrawing(drawing: ChartDrawingCreateInput): Promise<ChartDrawing> {
    if (!drawTemporarily) return (await savePracticeDrawing(drawing))!;
    if (!active || !visibleAt || !ready || playing) throw new Error("Pause Practice before drawing.");
    if (drawing.anchors.some((anchor) => Date.parse(anchor.time) > Date.parse(visibleAt))) {
      throw new Error("Chọn điểm neo trên phần chart đã hiển thị.");
    }
    const created: ChartDrawing = {
      ...drawing, id: "temporary-" + createRandomUuid(), properties: drawing.properties ?? {},
      content: drawing.content ?? null, locked: false, hidden: false, revision: 1,
      created_by: "Practice", created_at: visibleAt, updated_at: visibleAt,
    };
    setTemporaryDrawings((current) => [...current, created]);
    return created;
  }

  async function updateDrawing(drawing: ChartDrawing, patch: Partial<Pick<ChartDrawing, "anchors" | "properties" | "content" | "locked" | "hidden">>) {
    if (drawing.id.startsWith("temporary-")) {
      if (!ready || !visibleAt || playing) throw new Error("Pause Practice before editing drawings.");
      if (patch.anchors?.some((anchor) => Date.parse(anchor.time) > Date.parse(visibleAt))) {
        throw new Error("Chọn điểm neo trên phần chart đã hiển thị.");
      }
      const updated = { ...drawing, ...patch, updated_at: visibleAt, revision: drawing.revision + 1 };
      setTemporaryDrawings((current) => current.map((item) => item.id === updated.id ? updated : item));
      return updated;
    }
    if (drawTemporarily) throw new Error("Drawing này thuộc phiên đã lưu.");
    const { id, symbol, drawing_type, origin_timeframe, visible_timeframes, anchors, properties, content, locked } = drawing;
    return (await savePracticeDrawing({ symbol, drawing_type, origin_timeframe, visible_timeframes, anchors, properties, content, locked, ...patch }, id))!;
  }

  async function removeDrawing(drawing: ChartDrawing) {
    if (drawing.id.startsWith("temporary-")) {
      if (!ready || playing) throw new Error("Pause Practice before editing drawings.");
      setTemporaryDrawings((current) => current.filter((item) => item.id !== drawing.id));
      return;
    }
    if (drawTemporarily) throw new Error("Drawing này thuộc phiên đã lưu.");
    await savePracticeDrawing(null, drawing.id);
  }

  function resetView() {
    window.localStorage.removeItem(storageKey);
    setSavedId(null);
    setSession(null);
    setReviewAt(null);
    setEditId("");
    setFocusLine(undefined);
    setAddEntityKind(null);
    setError(null);
    setPlaying(false);
    setTemporaryDrawings([]);
    setTemporaryMode(false);
    void sessions.refetch();
  }

  const payload = chart.data && active && {
    ...chart.data.payload,
    replay: { ...chart.data.payload.replay!, backtest_run_id: active.id, manual_session: true },
    layers: { ...chart.data.payload.layers, trades: chartAtCursor ? visibleTrades ?? [] : [],
      replay_lines: chartAtCursor
        ? (visibleLines ?? []).filter((line) => active.finished || line.state !== "cancelled")
        : [] },
  };

  return (
    <div className="flex h-full min-h-0 flex-col overflow-auto bg-ink-950 text-slate-100">
      <header className="flex flex-wrap items-center gap-2 border-b border-ink-700 bg-ink-900 px-3 py-2">
        <button type="button" className={button} onClick={onExit}>
          {window.location.pathname === "/replay-chart" ? "← Replay" : "← Realtime"}
        </button>
        <strong className="text-sm text-cyan-200">Practice Replay</strong>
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
            <button type="button" className={button} disabled={!playing && !editable}
              onClick={() => { setAddEntityKind(null); setPlaying(!playing); }}>{playing ? "Pause" : "Play"}</button>
            <button type="button" className={button} disabled={!editable || playing} onClick={() => act({ kind: "next" })}>Next M15 →</button>
            <select aria-label="Replay speed" className={input} value={speed} onChange={(event) => setSpeed(Number(event.target.value))}>
              <option value={2}>0.5×</option><option value={1}>1×</option><option value={0.5}>2×</option><option value={0.25}>4×</option>
            </select>
            <button type="button" className={button} disabled={!editable || playing} onClick={() => act({ kind: "finish" })}>Kết thúc và lưu</button>
          </>}
          {savedFinished ? <button type="button" className={button} disabled={busy}
            onClick={() => void request(() => downloadManualReplayReport(active.id)).catch(() => undefined)}>Tải báo cáo HTML</button> : null}
          <button type="button" className={button} disabled={busy} onClick={resetView}>Sessions</button>
          {!active.finished ? <button type="button" className={button} disabled={busy}
            onClick={() => void request(async () => setSession(await readManualReplay(active.id))).catch(() => undefined)}>Tải lại phiên</button> : null}
        </> : <>
          <label className="flex items-center gap-2 text-xs text-slate-300">
            Bắt đầu (UTC)
            <input className={input} type="datetime-local" value={start} onChange={(event) => setStart(event.target.value)} />
          </label>
          <button type="button" className={button} disabled={busy || saved.isFetching || !start} onClick={() => beginSession()}>Bắt đầu</button>
          {sessions.data?.length ? <select aria-label="Resume a Practice session" className={input} value="" disabled={busy}
            onChange={(event) => {
              window.localStorage.setItem(storageKey, event.target.value);
              setSavedId(event.target.value);
            }}>
            <option value="">Resume a session</option>
            {sessions.data.map((item) => <option key={item.id} value={item.id}>
              {item.symbol} · {utcLabel(item.started_at)} · {item.finished ? "Saved" : item.needs_upgrade ? "Cần nâng cấp" : "In progress"}
            </option>)}
          </select> : null}
          {pendingUpgrade ? <button type="button" className={button} disabled={busy}
            onClick={() => {
              if (!window.confirm("Tính lại các giao dịch trong phiên này theo quy tắc đặt lệnh mới?")) return;
              void request(async () => {
                setSession(await upgradePracticePricing(pendingUpgrade.id));
                setSavedId(null);
                void sessions.refetch();
              }).catch(() => undefined);
            }}>Nâng cấp phiên</button> : null}
          {saved.isError ? <button type="button" className={button} disabled={busy} onClick={resetView}>Mở phiên mới</button> : null}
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
          <button type="button" className={button} aria-pressed={showNotes} onClick={() => setShowNotes(!showNotes)}>Notes</button>
          <button type="button" className={button} aria-pressed={showEma} onClick={() => setShowEma(!showEma)}>EMA</button>
          {active.finished ? <span className="text-xs text-slate-300">Vẽ tạm</span> : (
            <button type="button" className={button + (temporaryMode ? " border-cyan-400 text-cyan-200" : "")}
              aria-pressed={temporaryMode} disabled={playing || !ready}
              onClick={() => setTemporaryMode(!temporaryMode)}>Vẽ tạm</button>
          )}
          <select aria-label="Volume Profile" className={input} value={volume ?? ""} onChange={(event) => {
            setVolume((event.target.value || null) as ReplayVolume | null);
            if (event.target.value) setShowVolumeProfiles(true);
          }}>
            <option value="">Volume Profile</option><option value="prev">VP phiên trước</option><option value="today">VP phiên hiện tại</option>
          </select>
          {!active.finished ? (
            <select aria-label="Add entity" className={input} disabled={!editable || playing}
              value={addEntityKind === "line_buy" || addEntityKind === "line_sell" ? addEntityKind : ""}
              onChange={(event) => {
                const kind = event.target.value;
                setAddEntityKind(kind === "line_buy" || kind === "line_sell" ? kind : null);
              }}>
              <option value="">Add entity</option><option value="line_buy">Line Buy</option><option value="line_sell">Line Sell</option>
            </select>
          ) : null}
        </div>
      ) : null}
      {error || saved.error || chart.error ? <div role="alert" className="px-3 py-2 text-xs text-rose-300">
        {error ?? saved.error?.message ?? chart.error?.message}
      </div> : null}
      {chart.data?.volume_error ? <div className="px-3 py-1 text-xs text-amber-300">{chart.data.volume_error}</div> : null}
      {!active && !saved.isFetching ? <p className="px-4 py-4 text-sm text-slate-300">Chọn một mốc UTC để bắt đầu từ nến M15 đã đóng gần nhất.</p> : null}
      {payload ? <>
        <ContextStrip payload={payload} />
        <main className="grid min-h-[560px] flex-1 grid-cols-1 lg:grid-cols-[minmax(0,1fr)_280px]">
          <div className="relative min-h-[420px]">
            <TradingChart payload={payload} drawings={[
              ...(chart.data?.drawings ?? []),
              ...temporaryDrawings.filter((drawing) => visibleAt && Date.parse(drawing.updated_at) <= Date.parse(visibleAt)
                && drawing.visible_timeframes.includes(timeframe) && !drawing.hidden),
            ]} onReplayLineSelect={setEditId}
              focusReplayLine={focusLine}
              viewIdentity={viewIdentity} onLoadOlder={canLoadOlder ? loadOlder : undefined}
              onPracticeDraft={editable && !playing ? ({ client_request_id: _, ...draft }) => act({ kind: "draft", ...draft }) : undefined}
              practiceDrawings={!playing ? {
                create: createDrawing,
                update: updateDrawing,
                remove: removeDrawing,
              } : undefined} />
            {chartAtCursor && chart.isPlaceholderData && chartLimit > limit ? (
              <div role="status" className="pointer-events-none absolute left-3 top-3 z-50 rounded bg-ink-950 px-2 py-1 text-xs text-cyan-200">Đang tải nến cũ…</div>
            ) : null}
          </div>
          <aside className="max-h-44 overflow-auto border-t border-ink-700 bg-ink-900 p-3 lg:max-h-none lg:border-l lg:border-t-0">
            {!active.finished ? <section className="mb-4 border-b border-ink-700 pb-3">
              <h2 className="mb-2 text-sm font-semibold">Line Prices</h2>
              {workingLines.length === 0 && <p className="text-xs text-slate-400">Add entity → Line Buy / Sell</p>}
              {workingLines.map((line) => <button type="button" key={line.id} className={button + " mb-1 flex w-full items-center justify-between"}
                aria-pressed={line.id === editId} onClick={() => setEditId(line.id)}>
                <span>{line.direction.toUpperCase()} · {line.price.toFixed(2)}</span><span>{line.state}</span>
              </button>)}
              {editLine && (editLine.state === "draft" || editLine.state === "armed") && active.default_config && active.line_sessions
                ? <PracticeLineEditor key={JSON.stringify([editLine.id, editLine.price, editLine.expires_at, editLine.config])}
                    line={editLine} initialConfig={active.default_config} sessions={active.line_sessions}
                    disabled={!editable || playing} act={act} />
                : editLine && ["triggered", "pending"].includes(editLine.state) ? <button type="button" className={button}
                    disabled={!editable || playing} onClick={() => act({ kind: "cancel", line_id: editLine.id })}>Cancel pending Line</button> : null}
            </section> : null}
            <h2 className="text-sm font-semibold">Lệnh mô phỏng</h2>
            {reviewAt ? null : <p className="my-2 text-xs tabular-nums text-slate-300">
              {active.closed_count} đã đóng · {active.total_r.toFixed(2)}R
              {active.pending_at_end ? " · 1 Limit chờ" : ""}{active.open_at_end ? " · 1 vị thế mở" : ""}
            </p>}
            {active.finished && active.run_id ? <p className="mb-2 break-all font-mono text-[10px] text-cyan-200">{active.run_id}</p> : null}
            {(active.finished ? active.trades : visibleTrades)?.slice().reverse().map((trade) => (
              <button type="button" key={trade.id} className={button + " mb-1 flex w-full items-center justify-between gap-2"}
                onClick={() => {
                  const line = active.lines.find((item) => item.id === trade.metadata.line_id);
                  const trigger = line?.events.find((event) => event.event === "triggered")?.at;
                  if (active.finished && trigger) {
                    setReviewAt(trigger === active.cursor_at ? null : trigger);
                    setFocusLine({ id: line.id });
                  }
                  setSelected({ kind: "trade", entity: trade });
                }}>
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
