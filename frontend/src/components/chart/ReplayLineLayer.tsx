import { useEffect, useState } from "react";
import { compactTime, price } from "../../lib/time";
import { lineRecoveryAppearance } from "../../store/lineReactionStore";
import type { ReplayLine, TradeOrder } from "../../types";

export interface ReplayLineBox {
  line: ReplayLine;
  x: number;
  y: number;
  width: number;
}

const EVENT_LABELS: Record<string, string> = {
  manual_draft: "Draft created", manual_save: "Config saved",
  armed: "Armed", triggered: "M15 trigger", signal_reset_session: "Re-armed",
  sent: "Order sent", filled: "Filled", closed: "Closed",
  line_invalidated_breakout: "H1 breakout", line_expired: "Line expired",
  signal_expired: "Signal expired", send_expired: "Send expired",
  pending_expired: "Limit expired", pending_cancelled: "Limit cancelled", send_rejected: "Rejected",
  manual_move: "Line moved", manual_extend: "Expiry extended", manual_cancelled: "Line cancelled",
};

export function ReplayLineLayer({ boxes, lines, symbolRunId, selectedTrade, trades, onSelectTrade, onSelectLine, focusLine }: {
  boxes: ReplayLineBox[];
  lines: ReplayLine[];
  symbolRunId: string;
  selectedTrade: TradeOrder | null;
  trades: TradeOrder[];
  onSelectTrade: (trade: TradeOrder) => void;
  onSelectLine?: (id: string) => void;
  focusLine?: { id: string };
}) {
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [closedTradeId, setClosedTradeId] = useState<string | null>(null);
  useEffect(() => {
    if (focusLine) setSelectedId(focusLine.id);
  }, [focusLine]);
  const linkedTradeId = selectedTrade?.metadata.run_id === symbolRunId &&
    selectedTrade.id !== closedTradeId ? selectedTrade.id : null;
  const selected = lines.find((line) => selectedId
    ? line.id === selectedId
    : linkedTradeId !== null && line.trade_id === linkedTradeId);
  const trade = selected?.trade_id ? trades.find((item) => item.id === selected.trade_id) : undefined;

  return (
    <>
      {boxes.map(({ line, x, y, width }) => {
        const active = selected?.id === line.id;
        const ended = line.ended_at !== null;
        const isBuy = line.direction === "long";
        const recovery = line.config ? lineRecoveryAppearance(line.direction, line.config.recovery_side) : null;
        const lineColor = isBuy ? "border-emerald-400" : "border-rose-400";
        const textColor = recovery?.textColor ?? (isBuy ? "text-emerald-200" : "text-rose-200");
        return (
          <button
            key={line.id}
            type="button"
            title={`${line.direction.toUpperCase()} ${price(line.price)} · ${line.state} · ${line.id}`}
            aria-label={`Inspect ${line.direction} Line at ${price(line.price)}`}
            aria-pressed={active}
            data-replay-line
            className={`pointer-events-auto absolute z-[37] h-5 -translate-y-1/2 text-left ${active ? "opacity-100" : ended ? "opacity-45 hover:opacity-90" : "opacity-80 hover:opacity-100"}`}
            style={{ left: x, top: y, width }}
            onClick={(event) => {
              event.stopPropagation();
              setSelectedId(line.id);
              setClosedTradeId(null);
              onSelectLine?.(line.id);
            }}
          >
            <span className={`absolute inset-x-0 top-1/2 border-t ${ended ? "border-dashed" : ""} ${lineColor}`} />
            <span className={`absolute right-0 top-1/2 -translate-y-full whitespace-nowrap rounded bg-ink-950/90 px-1 text-[10px] ${textColor}`}>
              {line.fibonacci ? `Fib ${line.fibonacci.ratio} · ` : ""}{price(line.price)} · {line.state}
              {recovery && ` · ${recovery.label}`}
            </span>
          </button>
        );
      })}
      {selected ? (
        <section className="pointer-events-auto absolute left-3 top-3 z-[60] max-h-[60%] w-72 max-w-[calc(100%-1.5rem)] overflow-auto rounded-md border border-ink-700 bg-ink-950/95 p-3 text-xs text-slate-200">
          <div className="flex items-center justify-between gap-2">
            <strong>{selected.direction.toUpperCase()} {price(selected.price)} · {selected.state}</strong>
            <button type="button" className="px-1 text-slate-400 hover:text-white" aria-label="Close Line details"
              onClick={() => { setSelectedId(null); setClosedTradeId(linkedTradeId); }}>×</button>
          </div>
          <div className="mt-1 break-all font-mono text-[10px] text-slate-400">{selected.id}</div>
          <div className="mt-1 text-slate-400">Expiry · {compactTime(selected.expires_at)} UTC</div>
          {selected.fibonacci ? <div className="mt-1 text-slate-300">
            Fib {selected.fibonacci.ratio} · H1 {price(selected.fibonacci.start_price)} → {price(selected.fibonacci.end_price)}
          </div> : null}
          <ol className="mt-2 grid gap-1">
            {selected.events.map((event, index) => {
              const signal = event.signal;
              const recoveryDirection = signal?.recovery_direction ?? selected.direction;
              const recovery = recoveryDirection === "long" ? signal?.recovery_long_size : signal?.recovery_short_size;
              return (
                <li key={`${event.at}-${index}`}>
                  <span className="text-slate-400">{compactTime(event.at)} UTC</span> · {EVENT_LABELS[event.event] ?? event.event}
                  {signal ? <div className="ml-2 text-slate-300">
                    Nến {compactTime(signal.signal_time)} UTC · close {price(signal.reference_price)}
                    {typeof recovery === "number" ? ` · recovery ${price(recovery)}` : ""}
                    {typeof signal.recovery_price_threshold === "number" ? ` / ${price(signal.recovery_price_threshold)}` : ""}
                  </div> : null}
                  {typeof event.h1_close === "number" ? (
                    <div className="ml-2 text-slate-300">
                      H1 close {price(event.h1_close)}
                      {event.consecutive_closes
                        ? ` · ${event.consecutive_closes} consecutive closes beyond swing`
                        : ` · break ${price(event.penetration)} / ${price(event.breakout_margin)}`}
                    </div>
                  ) : null}
                  {event.reason && event.event !== "line_invalidated_breakout"
                    ? <div className="ml-2 text-slate-400">{event.reason}</div> : null}
                </li>
              );
            })}
          </ol>
          {trade ? (
            <button type="button" className="mt-2 rounded border border-cyan-500/40 px-2 py-1 text-cyan-200"
              onClick={() => { setSelectedId(null); setClosedTradeId(null); onSelectTrade(trade); }}>
              View linked trade
            </button>
          ) : null}
        </section>
      ) : null}
    </>
  );
}
