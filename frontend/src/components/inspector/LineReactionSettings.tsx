import { useId, type Dispatch, type SetStateAction } from "react";
import type { LineSession } from "../../api/lineReaction";
import type { LineConfig as Config } from "../../store/lineReactionStore";

export const sessionRecoveryDefaults: Record<string, number> = {
  asian: 9,
  london: 8,
  london_ny: 12,
  new_york: 10,
};

type NumberFieldOptions = { step: string; min: number; max: number };
const numberFields: Record<"recovery_ratio" | "body_period" | "stop_buffer_atr" | "max_stop_h1_atr" | "limit_offset" | "limit_ttl_minutes" | "partial_trigger_r" | "partial_fraction", NumberFieldOptions> = {
  recovery_ratio: { step: "0.1", min: 1, max: 10 },
  body_period: { step: "1", min: 5, max: 100 },
  stop_buffer_atr: { step: "0.05", min: 0, max: 1 },
  max_stop_h1_atr: { step: "any", min: 0.01, max: 1 },
  limit_offset: { step: "0.5", min: 0, max: 50 },
  limit_ttl_minutes: { step: "1", min: 5, max: 1440 },
  partial_trigger_r: { step: "0.05", min: 0.5, max: 1.5 },
  partial_fraction: { step: "0.05", min: 0, max: 0.5 },
};

export function RecoveryDirectionSwitch({ config, setConfig, direction, disabled }: {
  config: Config;
  setConfig: Dispatch<SetStateAction<Config>>;
  direction: string;
  disabled?: boolean;
}) {
  const groupName = useId();
  const opposite = config.recovery_side === "opposite";
  const both = config.recovery_side === "both";
  const isBuy = direction === "long";
  const activeRecovery = both ? "both" : isBuy !== opposite ? "long" : "short";

  return <fieldset disabled={disabled} className="mt-3 min-w-0 disabled:opacity-60">
    <legend className="mb-1.5 text-xs font-medium text-slate-300">Recovery M15 cần chờ</legend>
    <div className="grid grid-cols-3 gap-1 rounded-md border border-ink-700 bg-ink-950 p-1">
      {([
        { label: "Recovery Long", value: "long", colors: "peer-checked:border-emerald-400/50 peer-checked:bg-emerald-400/20 peer-checked:text-emerald-200" },
        { label: "Recovery Short", value: "short", colors: "peer-checked:border-rose-400/50 peer-checked:bg-rose-400/20 peer-checked:text-rose-200" },
        { label: "Both", value: "both", colors: "peer-checked:border-cyan-400/50 peer-checked:bg-cyan-400/20 peer-checked:text-cyan-200" },
      ]).map(({ label, value, colors }) => <label key={value}>
        <input type="radio" name={groupName} className="peer sr-only" checked={activeRecovery === value}
          onChange={() => setConfig(current => ({ ...current, recovery_side: value === "both" ? "both" : direction === value ? "same" : "opposite" }))} />
        <span className={`flex min-h-9 cursor-pointer items-center justify-center rounded border border-transparent px-1 text-center text-xs font-semibold text-slate-400 hover:bg-white/5 peer-focus-visible:ring-2 peer-focus-visible:ring-inset peer-focus-visible:ring-cyan-300 peer-disabled:cursor-default ${colors}`}>{label}</span>
      </label>)}
    </div>
    <p className="mt-2 text-xs text-slate-300">
      Lệnh sẽ đặt <strong>{isBuy ? "BUY" : "SELL"}{opposite ? " Market" : ""}</strong>
      {opposite && <> · SL 1 ATR H1 · TP {config.reverse_risk_reward ?? 2}R</>}
    </p>
    {both && <p className="mt-1 text-[11px] text-slate-400">Recovery ngược hướng Line dùng Market · SL 1 ATR H1 · TP {config.reverse_risk_reward ?? 2}R.</p>}
  </fieldset>;
}

export function LineReactionSettings({ config, setConfig, sessions, showToast, practice = false, recoveryEntryMode }: {
  config: Config;
  setConfig: Dispatch<SetStateAction<Config>>;
  sessions: LineSession[];
  showToast: (kind: "success" | "error", text: string) => void;
  practice?: boolean;
  recoveryEntryMode?: "auto" | "market" | "limit";
}) {
  const opposite = config.recovery_side === "opposite";
  const both = config.recovery_side === "both";
  const field = (key: keyof typeof numberFields, label: string) => {
    const limits = key === "max_stop_h1_atr"
      ? { ...numberFields[key], min: Math.max(numberFields[key].min, config.min_stop_h1_atr ?? 0.618) }
      : numberFields[key];
    return (
    <label className="grid gap-1 text-xs text-slate-300">{label}
      <input className="rounded bg-ink-950 p-2" type="number" required step={limits.step} min={limits.min} max={limits.max} value={Number(config[key])}
        onInvalid={event => {
          event.preventDefault();
          showToast("error", `${label}: nhập từ ${limits.min} đến ${limits.max}, bước ${limits.step}.`);
        }}
        onChange={event => setConfig({ ...config, [key]: Number(event.target.value) })} />
    </label>
    );
  };
  const maxRecovery = config.max_recovery_price;
  const maxOnlySessions = sessions.filter(s => maxRecovery != null && config.recovery_mode === "session_price"
    && config.trade_sessions.includes(s.value)
    && (config.recovery_price_by_session?.[s.value] ?? sessionRecoveryDefaults[s.value]) > maxRecovery);
  const toggleSession = (value: string) => setConfig(current => {
    if (current.recovery_mode === "session_price" && value === "off_hours") return current;
    const selected = current.trade_sessions.includes(value)
      ? current.trade_sessions.filter(session => session !== value)
      : [...current.trade_sessions, value];
    return selected.length ? { ...current, trade_sessions: selected } : current;
  });
  const setRecoveryMode = (mode: "average_body" | "price" | "session_price") => setConfig(current => ({
    ...current,
    recovery_mode: mode,
    trade_sessions: mode === "session_price"
      ? current.trade_sessions.filter(session => session !== "off_hours")
      : current.trade_sessions,
    recovery_price_by_session: {
      ...sessionRecoveryDefaults,
      ...current.recovery_price_by_session,
    },
  }));
  const setSessionRecovery = (session: string, price: number) => setConfig(current => ({
    ...current,
    recovery_price_by_session: {
      ...sessionRecoveryDefaults,
      ...current.recovery_price_by_session,
      [session]: price,
    },
  }));
  return <>
        <fieldset className="grid gap-1.5">
          <legend className="mb-1 text-xs text-slate-300">Phiên giao dịch <span className="text-slate-500">· {config.trade_sessions.length}/{sessions.length} đã chọn</span></legend>
          <div className="grid grid-cols-2 gap-1 rounded-md border border-ink-700 bg-ink-950 p-2">
            {sessions.map(session => {
              const disabled = config.recovery_mode === "session_price" && session.value === "off_hours";
              return <label key={session.value} className={`flex items-center gap-2 rounded px-1.5 py-1 text-xs ${disabled ? "cursor-not-allowed opacity-50" : "cursor-pointer hover:bg-white/5"}`}>
                <input type="checkbox" disabled={disabled} checked={!disabled && config.trade_sessions.includes(session.value)} onChange={() => toggleSession(session.value)} />
                <span><span className="block">{session.label}</span><span className="text-[9px] text-slate-500">{disabled ? "Tắt theo profile" : `${session.start_utc}–${session.end_utc} UTC`}</span></span>
              </label>;
            })}
          </div>
          <p className="text-[10px] text-slate-500">Giờ cố định UTC · profile theo phiên luôn tắt Off-hours.</p>
        </fieldset>
        <div className="grid grid-cols-2 gap-2">
          <div className={`col-span-2 rounded-lg border p-3 ${config.recovery_mode !== "average_body" ? "border-amber-400/60 bg-amber-400/10" : "border-cyan-400/60 bg-cyan-400/10"}`}>
            <p className="mb-2 text-[10px] font-semibold uppercase tracking-wider text-slate-300">Chế độ recovery</p>
            <button type="button" role="switch" aria-label="Recovery theo Price" aria-checked={config.recovery_mode !== "average_body"}
              className="flex w-full items-center justify-between gap-2 rounded focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-white"
              onClick={() => setRecoveryMode(config.recovery_mode === "average_body" ? "session_price" : "average_body")}>
              <span className={`text-xs font-semibold ${config.recovery_mode === "average_body" ? "text-cyan-200" : "text-slate-500"}`}>Average body</span>
              <span aria-hidden="true" className={`relative h-6 w-11 shrink-0 rounded-full transition-colors ${config.recovery_mode !== "average_body" ? "bg-amber-400" : "bg-cyan-400"}`}>
                <span className={`absolute left-0.5 top-0.5 h-5 w-5 rounded-full bg-white shadow transition-transform motion-reduce:transition-none ${config.recovery_mode !== "average_body" ? "translate-x-5" : "translate-x-0"}`} />
              </span>
              <span className={`text-xs font-semibold ${config.recovery_mode !== "average_body" ? "text-amber-200" : "text-slate-500"}`}>Price</span>
            </button>
            {config.recovery_mode !== "average_body" ? <div className="mt-3 grid grid-cols-2 rounded-md bg-ink-950/70 p-1 text-[11px]">
              <button type="button" className={`rounded px-2 py-1.5 ${config.recovery_mode === "price" ? "bg-amber-400/20 font-semibold text-amber-200" : "text-slate-500"}`} onClick={() => setRecoveryMode("price")}>Cố định</button>
              <button type="button" className={`rounded px-2 py-1.5 ${config.recovery_mode === "session_price" ? "bg-amber-400/20 font-semibold text-amber-200" : "text-slate-500"}`} onClick={() => setRecoveryMode("session_price")}>Theo phiên</button>
            </div> : null}
            <p className={`mt-2 text-[11px] ${config.recovery_mode !== "average_body" ? "text-amber-200" : "text-cyan-200"}`}>
              {config.recovery_mode === "session_price" ? "Ngưỡng lấy theo phiên của cây M15" : config.recovery_mode === "price" ? "Đang dùng số giá cố định" : "Đang dùng hệ số × thân nến trung bình"}
            </p>
          </div>
          {config.recovery_mode === "session_price" ? <div className="col-span-2 grid grid-cols-2 gap-2 rounded-md border border-amber-400/20 bg-ink-950/60 p-2">
            {sessions.filter(session => session.value !== "off_hours").map(session => <label key={session.value} className="grid gap-1 text-[11px] text-slate-300">{session.label}
              <input type="number" required min="0.5" max="50" step="0.5" className="rounded bg-ink-950 p-2" value={config.recovery_price_by_session?.[session.value] ?? sessionRecoveryDefaults[session.value]}
                onChange={event => setSessionRecovery(session.value, Number(event.target.value))} />
            </label>)}
            <div className="col-span-2 flex items-center justify-between rounded bg-rose-400/5 px-2 py-1.5 text-[11px]"><span className="text-slate-400">Off-hours</span><strong className="text-rose-300">Tắt · không trade</strong></div>
          </div> : config.recovery_mode === "price" ? <label className="grid gap-1 text-xs">Recovery (giá)<input type="number" required min="0.5" max="50" step="0.5" className="rounded bg-ink-950 p-2" value={config.recovery_price ?? 8} onChange={event => setConfig({ ...config, recovery_price: Number(event.target.value) })} /></label> : field("recovery_ratio", "Recovery / body")}
          <div className="col-span-full grid gap-1 text-xs">
            <label className="grid gap-1">Max Recovery (giá)
              <input type="number" min="0.001" step="any" placeholder="Không giới hạn" className="rounded bg-ink-950 p-2"
                value={maxRecovery ?? ""} onChange={event => setConfig({ ...config,
                  max_recovery_price: event.target.value === "" ? null : Number(event.target.value) })} />
            </label>
            {maxOnlySessions.length > 0 && <span className="text-cyan-300">{maxOnlySessions.map(s => s.label).join(", ")} · Chỉ xét Recovery ≤ {maxRecovery} giá</span>}
            {config.recovery_mode === "price" && maxRecovery != null && maxRecovery < (config.recovery_price ?? 8)
              && <span className="text-cyan-300">Chỉ xét Recovery ≤ {maxRecovery} giá</span>}
          </div>
          {config.recovery_mode === "average_body" ? field("body_period", "Số nến baseline") : config.recovery_mode === "price" ? <div aria-hidden="true" /> : null}
          {!opposite && <>
          <label className="col-span-2 flex min-h-11 cursor-pointer items-center gap-2 rounded border border-ink-700 bg-ink-950 px-2 py-1.5 text-xs text-slate-200 hover:bg-ink-900">
            <input type="checkbox" checked={config.stop_mode !== "trigger_wick"}
              className="accent-cyan-400 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cyan-300"
              onChange={event => {
                const stopMode = event.currentTarget.checked ? "prior_m15_extreme" : "trigger_wick";
                setConfig(current => ({ ...current, stop_mode: stopMode }));
              }} />
            <span>
              <span className="block font-semibold">{recoveryEntryMode
                ? "SL theo cực trị 4 nến M15 trước trigger"
                : "SL theo cực trị 4 nến M15 trước và cả nến trigger"}</span>
              <span className="mt-0.5 block text-slate-400">Bỏ chọn để đặt SL theo râu nến trigger.</span>
            </span>
          </label>
          {field("stop_buffer_atr", "Buffer ATR M15")}
          {field("max_stop_h1_atr", "Max SL / ATR H1")}
          <p className="col-span-2 text-[10px] text-slate-400">Min SL · {config.min_stop_h1_atr ?? 0.618} × ATR H1</p>
          </>}
          {((!opposite && recoveryEntryMode !== "market") || recoveryEntryMode === "limit") && <>
            {field("limit_offset", "Trả giá từ close")}
            {field("limit_ttl_minutes", "Limit TTL (phút)")}
          </>}
        </div>
        {!opposite && (recoveryEntryMode === "market"
          ? <p className="text-[10px] text-slate-500">Bỏ qua tín hiệu nếu khoảng SL vượt Max SL.</p>
          : <p className="text-[10px] text-slate-500">{recoveryEntryMode === "limit" ? "Limit cần mức trả giá lớn hơn 0." : config.recovery_mode !== "average_body" ? "Price: Dis = 0 ưu tiên Market; Dis > 0 đặt Limit." : "Average body: từ 3x recovery, bot tự tính mức trả giá. Dis là mức tối thiểu."} Nếu khoảng SL vượt Max SL, bot chờ giá hồi bằng Limit.</p>)}
        {!opposite && <label className="grid gap-1 text-xs">{both ? "TP tối đa · Recovery cùng hướng" : "TP tối đa"}<select className="bg-ink-950 p-2"
          value={config.risk_reward} onChange={event => setConfig({ ...config, risk_reward: Number(event.target.value) })}>
          <option value="1.5">1,5R</option><option value="2">2R</option><option value="2.5">2,5R</option><option value="3">3R</option></select></label>}
        {(opposite || both) && <label className="grid gap-1 text-xs">{both ? "TP theo R · Recovery ngược hướng" : "TP theo R"}<select className="bg-ink-950 p-2"
          value={config.reverse_risk_reward ?? 2} onChange={event => setConfig({ ...config, reverse_risk_reward: Number(event.target.value) })}>
          <option value="1.5">1,5R</option><option value="2">2R</option><option value="2.5">2,5R</option><option value="3">3R</option></select></label>}
        {!practice && <>
        {!opposite && <label className="grid gap-1 text-xs">Cách chọn TP<select className="bg-ink-950 p-2" value={config.target_mode} onChange={event => setConfig({ ...config, target_mode: event.target.value })}>
          <option value="fixed_rr">Fixed RR</option><option value="wave_safe">Wave Safe</option><option value="wave_base">Wave Base</option></select></label>}
        <label className="text-xs"><input type="checkbox" checked={config.partial_enabled} onChange={event => setConfig({ ...config, partial_enabled: event.target.checked })} /> Quản lý tại R + BE</label>
        {config.partial_enabled && <div className="grid gap-1.5"><div className="grid grid-cols-2 gap-2">{field("partial_trigger_r", "Trigger R")}{field("partial_fraction", "Tỷ lệ chốt (0–0,5)")}</div><p className="text-[10px] text-slate-500">Đặt tỷ lệ chốt = 0 để chỉ dời SL về hòa vốn.</p></div>}
        </>}
  </>;
}
