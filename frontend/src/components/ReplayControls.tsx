import { LINE_REACTION_LABEL } from "../lib/playbookLabel";
import { ChevronLeft, ChevronRight, Pause, Play } from "lucide-react";
import type { ReplayLineRun, ReplayTimeline } from "../types";

type ReplayControlsProps = {
  isPlaying: boolean;
  speedSeconds: number;
  timeline: ReplayTimeline | undefined;
  currentIndex: number;
  onPlayingChange: (playing: boolean) => void;
  onSpeedChange: (seconds: number) => void;
  onStep: (delta: number) => void;
  onManualReplay?: () => void;
  lineRuns: ReplayLineRun[];
  lineRunId: string | null;
  onLineRunChange: (id: string) => void;
};

export function ReplayControls({
  isPlaying,
  speedSeconds,
  timeline,
  currentIndex,
  onPlayingChange,
  onSpeedChange,
  onStep,
  onManualReplay,
  lineRuns,
  lineRunId,
  onLineRunChange,
}: ReplayControlsProps) {
  const count = timeline?.count ?? 0;
  const currentTime = timeline?.times[currentIndex] ?? null;
  const canStepBack = currentIndex > 0;
  const canStepForward = count > 0 && currentIndex < count - 1;

  return (
    <section className="flex min-h-12 flex-wrap items-center gap-x-2 gap-y-1 border-b border-ink-700 bg-ink-900 px-2 py-1.5 sm:h-12 sm:flex-nowrap sm:justify-between sm:px-4 sm:py-0">
      <div className="flex min-w-0 items-center gap-2 sm:gap-3">
        <div className="hidden text-sm font-semibold text-cyan-200 sm:block">Replay Chart</div>
        <button
          className="inline-flex h-8 w-8 items-center justify-center rounded-md border border-ink-700 bg-ink-850 text-slate-200 hover:border-cyan-500 disabled:cursor-not-allowed disabled:opacity-40"
          disabled={!canStepBack}
          title="Previous candle"
          type="button"
          onClick={() => onStep(-1)}
        >
          <ChevronLeft size={16} />
        </button>
        <button
          className="inline-flex h-8 w-8 items-center justify-center rounded-md border border-cyan-400/60 bg-cyan-400/15 text-cyan-100 hover:bg-cyan-400/25 disabled:cursor-not-allowed disabled:opacity-40"
          disabled={count === 0}
          title={isPlaying ? "Pause replay" : "Play replay"}
          type="button"
          onClick={() => onPlayingChange(!isPlaying)}
        >
          {isPlaying ? <Pause size={15} /> : <Play size={15} />}
        </button>
        <button
          className="inline-flex h-8 w-8 items-center justify-center rounded-md border border-ink-700 bg-ink-850 text-slate-200 hover:border-cyan-500 disabled:cursor-not-allowed disabled:opacity-40"
          disabled={!canStepForward}
          title="Next candle"
          type="button"
          onClick={() => onStep(1)}
        >
          <ChevronRight size={16} />
        </button>
        <label className="flex items-center gap-1 text-xs text-slate-400 sm:gap-2">
          <span className="hidden sm:inline">sec/candle</span>
          <input
            className="h-8 w-14 rounded-md border border-ink-700 bg-ink-850 px-2 text-sm text-slate-100 outline-none disabled:cursor-not-allowed disabled:opacity-50 sm:w-20"
            min={0.1}
            step={0.1}
            type="number"
            value={speedSeconds}
            onChange={(event) => onSpeedChange(Math.max(0.1, Number(event.target.value) || 1))}
          />
        </label>
      </div>
      {onManualReplay ? (
        <button type="button" onClick={onManualReplay}
          className="h-8 shrink-0 rounded border border-cyan-600/60 bg-cyan-950/40 px-2 text-xs text-cyan-200">
          Practice
        </button>
      ) : null}
      {lineRuns.length ? (
        <select aria-label="Line Reaction backtest run" title={lineRunId ?? "Backtest run"} value={lineRunId ?? ""}
          className="h-8 min-w-0 max-w-[16rem] rounded border border-ink-700 bg-ink-850 px-2 text-xs text-slate-200"
          onChange={(event) => onLineRunChange(event.target.value)}>
          <option value="">All trades · no replay Lines</option>
          {lineRuns.map((run) => (
            <option key={run.id} value={run.id}>
              {`${LINE_REACTION_LABEL} · ${run.line_source === "manual-replay" ? "Manual" : run.line_source === "h1-fibonacci" ? "Fibonacci" : run.swing_offset ?? "–"} · ${run.id.slice(-8)}`}
            </option>
          ))}
        </select>
      ) : null}
      <div className="w-full truncate text-right text-[10px] text-slate-400 sm:w-auto sm:text-xs">
        {currentTime ? (
          <>
            <span className="font-semibold text-slate-200">{currentIndex + 1}</span> / {count} · {formatReplayTime(currentTime)}
          </>
        ) : (
          "Loading replay timeline"
        )}
      </div>
    </section>
  );
}

function formatReplayTime(value: string): string {
  return value.replace("T", " ").replace("+00:00", "");
}
