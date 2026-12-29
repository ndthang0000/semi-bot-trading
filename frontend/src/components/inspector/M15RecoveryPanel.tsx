import { tradingSessionAt } from "../../lib/tradingSession";
import { useEffect, useState } from "react";
import { Settings2 } from "lucide-react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { authFetch } from "../../api/auth";
import { fetchLineAccounts, type LineSession } from "../../api/lineReaction";
import type { LineConfig } from "../../store/lineReactionStore";
import { sessionRecoveryDefaults, LineReactionSettings } from "./LineReactionSettings";

const cases = [
  { key: "long_buy", label: "Long → BUY", same: true },
  { key: "long_sell", label: "Long → SELL", same: false },
  { key: "short_buy", label: "Short → BUY", same: false },
  { key: "short_sell", label: "Short → SELL", same: true },
] as const;
type CaseKey = typeof cases[number]["key"];
type RecoveryCase = { enabled: boolean; entry_mode: "auto" | "market" | "limit"; config: LineConfig };
type Profile = { duration_minutes: number; cases: Record<CaseKey, RecoveryCase> };
type Decision = {
  case_key?: CaseKey; signal_close?: string; detail: string; long_size?: number; short_size?: number;
  threshold?: number; threshold_unit?: "price" | "ratio"; recovery_ratio?: number; max_only?: boolean;
  levels?: { entry: number; entry_pending?: boolean; stop_loss: number; take_profit: number[]; expires_at: string };
};
type Attempt = Decision & { limit_deadline?: string; status: string; account_label: string };
type Snapshot = {
  selected_accounts: string[];
  profile: Profile; armed: boolean; legacy: boolean; updated_at: string | null;
  targets: { account: string; expires_at: string; stopped_cases?: CaseKey[] }[];
  decisions: {account: string; decision: Decision}[];
  attempts: Attempt[]; sessions: LineSession[];
};

const path = "/api/m15-recovery";
const queryKey = ["m15-recovery-settings"];

async function request<T>(path: string, method = "GET", body?: object): Promise<T> {
  const response = await authFetch(path, {
    method, ...(body ? { headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {}),
  });
  const result = await response.json();
  if (!response.ok) throw new Error(typeof result.detail === "string"
    ? result.detail
    : result.detail?.map?.((item: { msg: string }) => item.msg)?.join(" · ") ?? "Không thể cập nhật M15 Recovery");
  return result as T;
}

function threshold(rule: RecoveryCase, session: string) {
  const c = rule.config;
  if (!c.trade_sessions.includes(session) || (session === "off_hours" && c.recovery_mode === "session_price")) return null;
  if (c.recovery_mode === "average_body") return { value: c.recovery_ratio, unit: "×" };
  return { value: c.recovery_mode === "price" ? c.recovery_price ?? 8
    : c.recovery_price_by_session?.[session] ?? sessionRecoveryDefaults[session], unit: "" };
}

export function recoveryLabel(target: ReturnType<typeof threshold>, max?: number | null) {
  if (!target) return "Ngoài phiên";
  const { value: min, unit } = target;
  if (max == null) return `≥ ${min}${unit}`;
  if (unit) return `≥ ${min}${unit} · ≤ ${max} giá`;
  if (max < min) return `≤ ${max}`;
  return max === min ? `= ${max}` : `${min}–${max}`;
}

export function remainingTime(expiresAt: string, now: number) {
  const seconds = Math.ceil((Date.parse(expiresAt) - now) / 1000);
  if (!Number.isFinite(seconds)) return "—";
  if (seconds <= 0) return "Đã hết hạn";
  if (seconds < 60) return `${seconds}s remaining`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes}m remaining`;
  return `${Math.floor(minutes / 60)}h ${String(minutes % 60).padStart(2, "0")}m remaining`;
}

export function useRecoverySettings() {
  return useQuery({ queryKey, queryFn: () => request<Snapshot>(path), refetchInterval: 5000 });
}

export function useRecoveryClock() {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);
  return now;
}

function ArmedTargets({ targets }: Pick<Snapshot, "targets">) {
  const now = useRecoveryClock();
  return <>{targets.map(row => {
    const active = Date.parse(row.expires_at) > now;
    return <div key={row.account} className="flex flex-wrap justify-between gap-2 text-xs">
      <strong className={active ? "text-emerald-300" : "text-slate-400"}>{row.account}{active && " · Armed"}</strong>
      <span className="tabular-nums">{remainingTime(row.expires_at, now)}</span>
      {active && row.stopped_cases?.map(key => <span key={key} className="w-full text-amber-300">
        {cases.find(item => item.key === key)?.label} · Đã khóa sau SL. Dừng và Arm lại để mở khóa.
      </span>)}
    </div>;
  })}</>;
}

export function M15RecoveryPanel() {
  const [selected, setSelected] = useState<string[] | null>(null);
  const [busy, setBusy] = useState(false);
  const accounts = useQuery({ queryKey: ["m15-recovery-accounts"], queryFn: fetchLineAccounts, refetchInterval: 15000 });
  const query = useRecoverySettings();
  const data = query.data;
  useEffect(() => {
    if (data?.armed) setSelected(null);
  }, [data?.armed]);
  const targets = data?.armed ? data.targets.map(x => x.account)
    : (selected ?? data?.selected_accounts ?? []).filter(name => accounts.data?.some(x => x.label === name));
  return <section className="grid gap-3 border-b border-ink-700 p-4">
    <h3 className="font-semibold text-cyan-200">M15 Recovery</h3>
    <fieldset className="grid min-w-0 gap-1 text-xs">
      <legend className="mb-1 text-slate-400">Tài khoản</legend>
      {accounts.data?.map(({label}) => {
        const checked = targets.includes(label);
        return <label key={label} className={`flex cursor-pointer items-center gap-2 rounded-md border px-3 py-2 ${checked
          ? "border-cyan-400/40 bg-cyan-400/10 text-cyan-100" : "border-ink-700 text-slate-300"}`}>
          <input type="checkbox" checked={checked} disabled={busy || !data || data.armed} className="accent-cyan-300"
            onChange={() => setSelected(checked ? targets.filter(x => x !== label) : [...targets, label])}/>
          {label}
        </label>;
      })}
      {accounts.isLoading && <span>Đang tải tài khoản…</span>}
      {accounts.data?.length === 0 && <span>Không có tài khoản khả dụng.</span>}
    </fieldset>
    {accounts.error && <p role="alert" className="text-xs text-rose-300">{accounts.error.message}</p>}
    {data ? <RecoveryEditor accounts={targets} data={data} asOf={query.dataUpdatedAt} busy={busy} setBusy={setBusy}/>
      : <p className="text-xs text-slate-400">{query.error?.message ?? "Đang tải cấu hình…"}</p>}
  </section>;
}

function RecoveryEditor({ accounts, data, asOf, busy, setBusy }: {
  accounts: string[]; data: Snapshot; asOf: number; busy: boolean; setBusy: (busy: boolean) => void;
}) {
  const client = useQueryClient();
  const [draft, setDraft] = useState<Profile | null>(null);
  const [version, setVersion] = useState<string | null>(null);
  const [selected, setSelected] = useState<CaseKey | null>(null);
  const [error, setError] = useState("");
  const [editing, setEditing] = useState<RecoveryCase | null>(null);
  const [manual, setManual] = useState(false);
  const [customTime, setCustomTime] = useState(false);
  const profile = draft ?? data.profile;
  const changed = version !== data.updated_at;
  const stale = !!draft && changed;
  const editable = !busy && !stale && !data.legacy;
  const conflict = (profile.cases.long_buy.enabled && profile.cases.long_sell.enabled)
    || (profile.cases.short_buy.enabled && profile.cases.short_sell.enabled);
  const hasCase = cases.some(item => profile.cases[item.key].enabled);
  const selectedCase = cases.find(item => item.key === selected);
  const active = editing;
  const session = tradingSessionAt(new Date(asOf));
  const presets = ["BUY ONLY", "SELL ONLY", "CUSTOM"];
  const preset = manual ? 2 : cases.every(x => profile.cases[x.key].enabled === x.key.endsWith("buy")) ? 0
    : cases.every(x => profile.cases[x.key].enabled === x.key.endsWith("sell")) ? 1 : 2;
  const invalid = (rule: RecoveryCase) => rule.entry_mode === "limit" && !(rule.config.limit_offset > 0);
  const invalidCase = cases.find(x => profile.cases[x.key].enabled && invalid(profile.cases[x.key]));
  const remember = () => !draft && setVersion(data.updated_at);
  const change = (next: Profile) => {
    remember();
    setDraft(next);
    setError("");
  };
  const updateCase = (key: CaseKey, value: RecoveryCase) => {
    const next = { ...profile.cases, [key]: value };
    const other = cases.find(x => x.key !== key && x.key.split("_")[0] === key.split("_")[0] && next[x.key].enabled);
    if (value.enabled && other) next[other.key] = { ...next[other.key], enabled: false };
    change({ ...profile, cases: next });
  };
  const selectPreset = (index: number) => {
    setManual(index === 2);
    if (index === 2) return;
    const next = { ...profile.cases };
    for (const {key} of cases) next[key] = { ...next[key], enabled: key.endsWith(index ? "sell" : "buy") };
    change({ ...profile, cases: next });
  };
  const run = async (action: "save" | "arm" | "stop") => {
    setBusy(true);
    setError("");
    try {
      const operation = action === "save" && data.armed ? "apply" : action;
      const result = await request<Snapshot>(path + "/change", "POST", {
        action: operation, updated_at: data.updated_at,
        ...(action === "arm" ? { accounts } : {}), ...(action === "stop" ? {} : { profile }),
      });
      await client.cancelQueries({queryKey});
      client.setQueryData(queryKey, result);
      setVersion(null);
      setManual(false);
      setDraft(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const invalidDuration = !Number.isInteger(profile.duration_minutes) || profile.duration_minutes < 15 || profile.duration_minutes > 1440;
  const canSave = editable && !invalidCase && !!draft && (!data.armed || (hasCase && !conflict));
  const waiting = data.attempts.filter(a => ["cancelling", "reconciliation_required"].includes(a.status));
  return <div className="grid gap-3">
    {waiting.map(a => <p key={a.account_label} role="alert" className="text-xs text-amber-300">
      {a.account_label} · {a.status === "cancelling" ? "Đang chờ MT5 xác nhận hủy Limit. Lệnh vẫn có thể khớp." : "Đang chờ đối soát lệnh với MT5."}
    </p>)}
    {data.armed && <ArmedTargets targets={data.targets}/>}
    {data.legacy && <p className="text-xs text-amber-300">Phiên cũ giữ nguyên đến khi dừng hoặc hết hạn. Cấu hình chung áp dụng từ lần Arm kế tiếp.</p>}
    <div className="grid grid-cols-3 gap-1 rounded-lg bg-ink-950 p-1">
      {presets.map((name,i) => <button key={name} type="button" disabled={!editable} aria-pressed={preset === i}
        title={i === 2 ? "Giữ lựa chọn và chỉnh từng case" : name}
        className={`rounded py-2 text-[11px] font-semibold ${preset !== i ? "text-slate-400" : ["bg-emerald-400/20 text-emerald-200","bg-rose-400/20 text-rose-200","bg-cyan-400/20 text-cyan-200"][i]}`}
        onClick={() => { if (i !== preset) selectPreset(i); }}>{name}</button>)}
    </div>
    <div className="flex justify-between text-xs text-slate-400"><span>Recovery M15 → Lệnh</span><span className={session.textClass}>{session.label}</span></div>
    <div className="grid grid-cols-2 gap-2">
      {cases.map(item => {
        const rule = profile.cases[item.key];
        const target = threshold(rule, session.key);
        const max = rule.config.max_recovery_price;
        const offset = rule.config.limit_offset;
        const tp = item.same ? rule.config.risk_reward : rule.config.reverse_risk_reward ?? 2;
        return <div key={item.key} className={`grid rounded-md border p-2 text-xs ${rule.enabled ? "border-cyan-400/40 bg-cyan-400/5" : "border-ink-700"}`}>
          <label className="flex items-center gap-1.5 font-semibold cursor-pointer">
            <input type="checkbox" checked={rule.enabled} disabled={!editable}
              onChange={event => updateCase(item.key, { ...rule, enabled: event.target.checked })} />
            <span className={item.key.startsWith("long") ? "text-emerald-300" : "text-rose-300"}>{item.label.split(" ")[0]}</span> →
            <span className={item.key.endsWith("buy") ? "text-emerald-300" : "text-rose-300"}>{item.label.split(" ")[2]}</span>
          </label>
          <button type="button" aria-expanded={selected === item.key}
            aria-label={"Settings " + item.label}
            className="mt-2 grid gap-1.5 text-left text-[11px] text-slate-400"
            disabled={!editable} onClick={() => { setSelected(item.key); setEditing(rule); remember(); }}>
            {[
              ["Recovery", recoveryLabel(target, max)],
              ["Entry", rule.entry_mode.toUpperCase() + (rule.entry_mode !== "market" && offset ? (item.key.endsWith("buy") ? " −" : " +") + offset : "")],
              ["SL", !item.same ? "1 ATR H1" : rule.config.stop_mode === "trigger_wick" ? "Râu M15" : "Cấu trúc"],
              ["TP", (item.same && rule.config.target_mode?.startsWith("wave") ? "Wave ≤ " : "") + tp + "R"],
              ["Limit TTL", rule.entry_mode === "market" ? "—" : rule.config.limit_ttl_minutes + "m"],
            ].map(([name, value]) => <span key={name} className="flex flex-wrap justify-between gap-x-1">
              {name}
              <span className={name === "Recovery" && target && max != null ? "font-semibold text-amber-300" : "text-slate-200"}>{value}</span>
            </span>)}
            <span className={`flex items-center justify-center gap-1 rounded py-1.5 text-xs font-semibold ${selected === item.key ? "bg-cyan-300 text-slate-950" : "bg-cyan-400/10 text-cyan-200"}`}>
              <Settings2 size={14}/>{selected === item.key ? "Thu gọn" : "Settings"}
            </span>
          </button>
        </div>;
      })}
    </div>
    {conflict && <p role="alert" className="text-xs text-amber-300">Mỗi hướng Recovery chỉ được kích hoạt một hướng lệnh khi Arm.</p>}
    {!data.armed && <div className="grid gap-2 text-xs">
      <span className="text-slate-400">Thời gian chạy từ lúc Arm</span>
      <div className="flex gap-1">
        {[60,120,240,480,0].map(m => <button type="button" key={m} disabled={!editable}
          className={`flex-1 rounded border py-1.5 ${(customTime || ![60,120,240,480].includes(profile.duration_minutes) ? m === 0 : profile.duration_minutes === m) ? "border-cyan-400 text-cyan-200" : "border-ink-700"}`}
          onClick={() => { setCustomTime(!m); if (m) change({...profile,duration_minutes:m}); }}>{m ? m/60 + "H" : "Custom"}</button>)}
      </div>
      {(customTime || ![60,120,240,480].includes(profile.duration_minutes)) && <label>Phút (15–1440)
        <input className="ml-2 w-24 rounded bg-ink-950 p-2" type="number" min={15} max={1440} disabled={!editable}
          value={profile.duration_minutes} onChange={event => change({...profile,duration_minutes:Number(event.target.value)})}/>
      </label>}
    </div>}
    {invalidCase && <p role="alert" className="text-xs text-rose-300">{invalidCase.label} · Trả giá phải lớn hơn 0.</p>}
    {selectedCase && active && <dialog ref={el => { if (el && !el.open) el.showModal(); }}
      aria-label={"Recovery " + selectedCase.label} onCancel={() => setSelected(null)}
      className="m-auto max-h-[90dvh] w-[min(94vw,480px)] overflow-hidden rounded-xl border border-ink-700 bg-ink-900 p-0 text-slate-100 backdrop:bg-black/60">
      <form className="grid max-h-[calc(90dvh-2px)] grid-rows-[auto_minmax(0,1fr)_auto]" onSubmit={e => {
        e.preventDefault();
        if (invalid(active) || changed) return;
        updateCase(selectedCase.key, active);
        setSelected(null);
      }}>
      <header className="flex items-center justify-between border-b border-ink-700 p-4">
        <div><h3 className="font-semibold text-cyan-200">Recovery {selectedCase.label}</h3><span className="text-xs text-slate-400">M15 Recovery · {session.label}</span></div>
        <button type="button" aria-label="Đóng" className="px-2 text-xl" onClick={() => setSelected(null)}>×</button>
      </header>
      <div className="min-h-0 min-w-0 overflow-y-auto overscroll-contain">
        <fieldset disabled={!editable} className="grid min-w-0 gap-3 p-4">
      <label className="grid gap-1 text-xs">Sao chép cấu hình từ
        <select value="" className="rounded bg-ink-950 p-2" onChange={event => {
          const source = profile.cases[event.target.value as CaseKey];
          if (source) setEditing( { ...source, enabled: active.enabled,
            entry_mode: source.entry_mode === "auto" && !selectedCase.same ? "market" : source.entry_mode });
        }}>
          <option value="">Chọn case</option>
          {cases.filter(item => item.key !== selectedCase.key).map(item => <option key={item.key} value={item.key}>{item.label}</option>)}
        </select>
      </label>
      <label className="grid gap-1 text-xs">Cách vào lệnh
        <select className="rounded bg-ink-950 p-2" value={active.entry_mode}
          onChange={event => setEditing({ ...active, entry_mode: event.target.value as RecoveryCase["entry_mode"] })}>
          {selectedCase.same && <option value="auto">Auto theo Line Reaction</option>}
          <option value="market">Market</option><option value="limit">Limit trả giá</option>
        </select>
      </label>
      {!selectedCase.same && <p className="text-xs text-slate-300">SL 1 ATR H1 tính từ entry</p>}
      <LineReactionSettings sessions={data.sessions} showToast={(_, message) => setError(message)}
        config={{ ...active.config, recovery_side: selectedCase.same ? "same" : "opposite" }}
        recoveryEntryMode={active.entry_mode}
        setConfig={action => {
          const config: LineConfig = { ...active.config, recovery_side: selectedCase.same ? "same" : "opposite" };
          setEditing({ ...active, config: typeof action === "function" ? action(config) : action });
        }} />
        </fieldset>
      </div>
      <footer className="grid gap-2 border-t border-ink-700 bg-ink-900 p-3 text-xs">
        {invalid(active) && <span role="alert" className="text-rose-300">Limit cần mức trả giá lớn hơn 0.</span>}
        {changed && <span role="alert">Cấu hình đã thay đổi. Đóng và mở lại Settings.</span>}
        <div className="flex items-center justify-end gap-3">
          <button type="button" onClick={() => setSelected(null)}>Hủy</button>
          <button type="submit" disabled={!editable || invalid(active) || changed} className="rounded bg-cyan-300 px-3 py-2 font-semibold text-slate-950 disabled:opacity-40">Cập nhật</button>
        </div>
      </footer>
      </form>
    </dialog>}
    {stale && <p role="alert" className="text-xs text-amber-300">Cấu hình đã thay đổi. Tải lại trang để xem bản mới.</p>}

    <div className="flex flex-wrap gap-2 text-xs">
      <button type="button" onClick={() => void run("save")} disabled={!canSave || invalidDuration} className="rounded bg-cyan-800 px-2 py-2 disabled:opacity-40">{data.armed ? "Apply changes" : "Lưu Draft"}</button>
      {data.armed ? <button type="button" disabled={busy} onClick={() => void run("stop")}
        className="rounded bg-rose-800 px-2 py-2">Dừng &amp; hủy Limit ({accounts.length})</button>
        : <button type="button" disabled={!accounts.length || waiting.some(a => accounts.includes(a.account_label)) || !editable || invalidDuration || !!invalidCase || !hasCase || conflict}
          className="rounded bg-emerald-800 px-2 py-2 disabled:opacity-40" onClick={() => void run("arm")}>Arm ({accounts.length})</button>}
    </div>
    {error && <p role="alert" className="text-xs text-rose-300">{error}</p>}
    {data.decisions.map(row => <DecisionRow key={row.account} title={row.account + " · Worker"} decision={row.decision}/>)}
    {data.attempts.map(row => <DecisionRow key={row.account_label + row.signal_close} title={row.account_label + " · " + row.status} decision={row} deadline={row.limit_deadline}/>)}
  </div>;
}

function DecisionRow({ title, decision, deadline }: { title: string; decision: Decision; deadline?: string }) {
  const label = cases.find(item => item.key === decision.case_key)?.label;
  return <div className="grid gap-1 rounded border border-ink-700 bg-ink-950 p-2 text-xs text-slate-300">
    <strong>{title}{label && ` · ${label}`}</strong>
    {decision.signal_close && <span>{new Date(decision.signal_close).toLocaleString()}</span>}
    {decision.long_size != null && decision.short_size != null && <span>Long {decision.long_size.toFixed(2)} · Short {decision.short_size.toFixed(2)}</span>}
    {decision.threshold != null && <span>Ngưỡng {decision.max_only && "≤ "}{decision.threshold} {decision.threshold_unit === "ratio" ? "× thân nến" : "giá"}</span>}
    {decision.recovery_ratio != null && decision.threshold_unit === "ratio" && <span>Recovery {decision.recovery_ratio.toFixed(2)}×</span>}
    {decision.levels && <span>Entry {decision.levels.entry_pending ? "Chờ MT5 xác nhận" : decision.levels.entry.toFixed(3)} · SL {decision.levels.stop_loss.toFixed(3)} · TP {decision.levels.take_profit[0]?.toFixed(3)}
    </span>}
    {deadline && <span>Limit TTL · {new Date(deadline).toISOString().slice(0, 19).replace("T", " ")} UTC · {remainingTime(deadline, Date.now())}</span>}
    {decision.detail && <span>{decision.detail}</span>}
  </div>;
}
