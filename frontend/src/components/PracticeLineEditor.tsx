import { useState } from "react";
import type { ManualReplayAction } from "../api/manualReplay";
import type { LineSession } from "../api/lineReaction";
import type { LineConfig } from "../store/lineReactionStore";
import type { ReplayLine } from "../types";
import { LineReactionSettings, RecoveryDirectionSwitch } from "./inspector/LineReactionSettings";

type Props = {
  line: ReplayLine;
  initialConfig: LineConfig;
  sessions: LineSession[];
  disabled: boolean;
  act: (action: ManualReplayAction) => void;
};

export function PracticeLineEditor({ line, initialConfig, sessions, disabled, act }: Props) {
  const saved = line.config ?? initialConfig;
  const [config, setConfig] = useState(saved);
  const [price, setPrice] = useState(String(line.price));
  const [expiry, setExpiry] = useState(() => new Date(line.expires_at).toISOString().slice(0, 19));
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");
  const dirty = Number(price) !== line.price || Date.parse(expiry + "Z") !== Date.parse(line.expires_at)
    || JSON.stringify(config) !== JSON.stringify(saved);

  return <form className="mt-3 grid gap-3 rounded-lg border border-ink-700 p-3"
    onSubmit={(event) => {
      event.preventDefault();
      act({ kind: "save", line_id: line.id, price: Number(price), config, visual_end: expiry + "Z", reason });
    }}>
    <fieldset className="grid gap-3" disabled={disabled}>
      <div className="flex items-center justify-between text-xs">
        <strong>{line.direction.toUpperCase()} · {line.price.toFixed(2)}</strong><span>{line.state}</span>
      </div>
      <div className="rounded-md border border-ink-700 p-2">
        <label className="grid gap-1 text-xs">Giá Line<input type="number" step="any" min="0.001" required
          className="rounded bg-ink-950 p-2" value={price} onChange={(event) => setPrice(event.target.value)} /></label>
        <RecoveryDirectionSwitch direction={line.direction} config={config} setConfig={setConfig} />
      </div>
      <label className="grid gap-1 text-xs">Hết hạn (UTC)<input type="datetime-local" step="1" required
        className="min-w-0 rounded bg-ink-950 p-2" value={expiry} onChange={(event) => setExpiry(event.target.value)} /></label>
      <LineReactionSettings config={config} setConfig={setConfig} sessions={sessions} practice
        showToast={(_, message) => setError(message)} />
      <label className="grid gap-1 text-xs">Lý do (tuỳ chọn)<input className="rounded bg-ink-950 p-2"
        value={reason} maxLength={300} onChange={(event) => setReason(event.target.value)} /></label>
      {error && <p role="alert" className="text-xs text-rose-300">{error}</p>}
      <div className="grid grid-cols-3 gap-2 text-xs">
        <button type="submit" disabled={!dirty} className="rounded bg-cyan-700 px-2 py-2 disabled:opacity-40">Save</button>
        <button type="button" disabled={dirty || line.state !== "draft"} className="rounded bg-emerald-700 px-2 py-2 disabled:opacity-40"
          onClick={() => act({ kind: "arm", line_id: line.id, reason })}>{line.state === "armed" ? "Armed" : "Arm"}</button>
        <button type="button" className="rounded bg-rose-500/15 px-2 py-2 text-rose-200"
          onClick={() => act({ kind: "cancel", line_id: line.id, reason })}>Cancel</button>
      </div>
    </fieldset>
  </form>;
}
