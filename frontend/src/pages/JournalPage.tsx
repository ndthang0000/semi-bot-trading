import { displayPlaybook, LINE_REACTION_LABEL } from "../lib/playbookLabel";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Camera, ChevronDown, Image as ImageIcon, Maximize2, RotateCcw, SlidersHorizontal, Trash2, Upload, Users, X } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { toPng } from "html-to-image";
import {
  createTradeReviewAttachment,
  deleteTradeReviewAttachment,
  fetchJournalPatterns,
  fetchJournalTrades,
  fetchTradeReviewAttachments,
  JOURNAL_TRADE_QUERY_KEY,
  updateTradeReview,
} from "../api/chart";
import { authFetch } from "../api/auth";
import { fetchAccountLabels } from "../api/accounts";
import { useNavigationStore } from "../store/navigationStore";
import { accountBadgeClass } from "../lib/accountPresentation";
import { filterTradeReviewGroupsByAccounts, groupAccountExecutions, groupTradesForReview } from "../lib/tradeReviewGroups";
import { isTradeReviewComplete, type WeeklyReviewGateState } from "../lib/weeklyReview";
import {
  firstTakeProfitPrice,
  journalEntryPrice,
  journalOrderTime,
  takeProfitPrices,
  tradeLifecycleBadgeClass,
  tradeLifecycleLabel,
  tradeLifecycleStatus,
  type TradeLifecycleStatus,
} from "../lib/journalTrade";
import type {
  JournalPatternRow,
  OperatorReview,
  StrategyReview,
  TradeOrder,
  TradeReview,
  TradeReviewAttachment,
  TradeReviewGroup,
} from "../types";

type JournalTab = "trades" | "queue" | "patterns";

type Filters = {
  outcome: string;
  direction: string;
  reviewed: string;
  accounts: string[];
  playbook: string;
  status: "all" | TradeLifecycleStatus;
};

const JOURNAL_FILTERS_STORAGE_KEY = "semi-bot-journal-filters-v2";
const DEFAULT_FILTERS: Filters = { outcome: "all", direction: "all", reviewed: "all", accounts: [], playbook: "all", status: "all" };
const STATUS_FILTERS: Array<{ value: "all" | TradeLifecycleStatus; label: string }> = [
  { value: "all", label: "All" },
  { value: "pending", label: "Pending limit" },
  { value: "open", label: "Open position" },
  { value: "closed", label: "Closed" },
  { value: "expired", label: "Expired" },
  { value: "cancelled", label: "Cancelled" },
  { value: "failed", label: "Failed" },
];

function readJournalFilters(): Filters {
  try {
    const saved = JSON.parse(localStorage.getItem(JOURNAL_FILTERS_STORAGE_KEY) ?? "null");
    if (saved && typeof saved === "object") {
      const { account, accounts, ...rest } = saved;
      const selected = Array.isArray(accounts)
        ? accounts.filter((label): label is string => typeof label === "string" && label.length > 0)
        : typeof account === "string" && account !== "all" && account ? [account] : [];
      return { ...DEFAULT_FILTERS, ...rest, accounts: selected };
    }
  } catch {
    // Ignore stale filters from an older Journal version.
  }
  return DEFAULT_FILTERS;
}

const GRADES = ["A", "B", "C", "D"];
const VERDICTS = ["unreviewed", "good_trade", "bad_trade", "should_skip", "missed_context"];
const SHOULD_TRADE_AGAIN = ["unknown", "yes", "no", "conditional"];

const STRATEGY_SELECTS: Array<[keyof StrategyReview, string, string[]]> = [
  ["setup_grade", "Setup grade", ["a", "b", "c", "d"]],
  ["setup_validity", "Setup validity", ["valid", "weak", "invalid", "unclear"]],
  ["zone_quality", "Zone quality", ["strong", "normal", "weak"]],
  ["entry_quality", "Entry quality", ["good", "late", "early", "chase", "bad_price"]],
  ["sl_quality", "SL quality", ["good", "too_tight", "too_wide", "bad_structure"]],
  ["tp_quality", "TP quality", ["realistic", "too_far", "too_close"]],
  ["market_context", "Market context", ["aligned", "counter", "unclear"]],
  ["should_bot_trade_again", "Bot trade again", ["yes", "no", "conditional"]],
];

const OPERATOR_SELECTS: Array<[keyof OperatorReview, string, string[]]> = [
  ["operator_state", "State", ["calm", "anxious", "fomo", "doubt", "revenge", "tired"]],
  ["operator_action", "Action", ["no_intervention", "moved_sl", "closed_early", "cancelled_order", "reduced_risk", "increased_risk"]],
  ["intervention_result", "Intervention result", ["helped", "hurt", "neutral", "unknown"]],
  ["followed_plan", "Followed plan", ["yes", "no", "partial"]],
];

const STRATEGY_TAGS = [
  "good_zone", "weak_zone", "late_entry", "early_entry", "wide_sl", "atr_fallback",
  "internal_reject", "clean_reject", "slow_reaction", "counter_macro", "ranging_market",
  "low_volatility", "news_nearby", "friday_trade", "limit_order_good", "limit_order_missed",
];

const OPERATOR_TAGS = [
  "fear_moved_sl", "closed_too_early", "watched_chart_too_much", "trusted_bot",
  "ignored_plan", "panic_exit", "good_patience", "manual_override_helped", "manual_override_hurt",
];

const MISTAKE_OPTIONS = [
  "early_entry", "late_entry", "wrong_direction", "ignored_bias",
  "ignored_regime", "overtraded", "moved_sl", "sized_wrong", "fomo",
];

function fmt(iso: string | null): string {
  if (!iso) return "-";
  return new Date(iso).toLocaleString("en", {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "UTC",
    hour12: false,
  });
}

function metaVal(m: Record<string, unknown>, key: string): string {
  const top = m?.[key];
  if (top !== undefined && top !== null) return String(top);
  const nested = (m?.candidate_metadata as Record<string, unknown> | undefined)?.[key];
  if (nested !== undefined && nested !== null) return String(nested);
  return "-";
}

function metaNumber(m: Record<string, unknown>, key: string): number | null {
  const raw = m?.[key] ?? (m?.candidate_metadata as Record<string, unknown> | undefined)?.[key];
  const value = typeof raw === "number" ? raw : typeof raw === "string" ? Number(raw) : Number.NaN;
  return Number.isFinite(value) ? value : null;
}

function reviewOrEmpty(review: TradeReview | null | undefined) {
  return {
    strategy: review?.strategy_review ?? {},
    operator: review?.operator_review ?? {},
  };
}

function toggleListValue(values: string[] | undefined, value: string): string[] {
  const current = values ?? [];
  return current.includes(value) ? current.filter((item) => item !== value) : [...current, value];
}

function fileToDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(reader.error ?? new Error("Could not read file"));
    reader.readAsDataURL(file);
  });
}

function DetailPanel({ trade, group, reviewTargetId, onClose, onSaved }: {
  trade: TradeOrder;
  group: TradeReviewGroup;
  reviewTargetId: string;
  onClose: () => void;
  onSaved: () => void;
}) {
  const qc = useQueryClient();
  const existing = trade.review;
  const emptyReview = reviewOrEmpty(existing);
  const [grade, setGrade] = useState<string>(existing?.grade ?? "");
  const [verdict, setVerdict] = useState(existing?.verdict ?? "unreviewed");
  const [tags, setTags] = useState<string[]>(existing?.mistake_tags ?? []);
  const [shouldTrade, setShouldTrade] = useState(existing?.should_trade_again ?? "unknown");
  const [comment, setComment] = useState(existing?.comment ?? "");
  const [strategyReview, setStrategyReview] = useState<StrategyReview>(emptyReview.strategy);
  const [operatorReview, setOperatorReview] = useState<OperatorReview>(emptyReview.operator);
  const [dirty, setDirty] = useState(false);

  useEffect(() => {
    const nextReview = reviewOrEmpty(trade.review);
    setGrade(trade.review?.grade ?? "");
    setVerdict(trade.review?.verdict ?? "unreviewed");
    setTags(trade.review?.mistake_tags ?? []);
    setShouldTrade(trade.review?.should_trade_again ?? "unknown");
    setComment(trade.review?.comment ?? "");
    setStrategyReview(nextReview.strategy);
    setOperatorReview(nextReview.operator);
    setDirty(false);
  }, [trade.id, trade.review]);

  const attachmentsQuery = useQuery({
    queryKey: ["trade-attachments", reviewTargetId],
    queryFn: () => fetchTradeReviewAttachments(reviewTargetId),
    staleTime: 15_000,
  });

  const saveMutation = useMutation({
    mutationFn: () => updateTradeReview(reviewTargetId, {
      grade: grade || null,
      verdict,
      mistake_tags: tags,
      should_trade_again: shouldTrade,
      comment,
      reviewer: "human",
      strategy_review: strategyReview,
      operator_review: operatorReview,
    }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["journal-trades"] });
      qc.invalidateQueries({ queryKey: ["journal-patterns"] });
      setDirty(false);
      onSaved();
    },
  });

  const uploadMutation = useMutation({
    mutationFn: (input: { imageData: string; caption: string }) => createTradeReviewAttachment(reviewTargetId, {
      kind: "review",
      image_data: input.imageData,
      caption: input.caption,
      chart_symbol: "XAUUSD",
      chart_timeframe: "H1",
    }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["trade-attachments", reviewTargetId] }),
  });

  const deleteMutation = useMutation({
    mutationFn: (attachmentId: string) => deleteTradeReviewAttachment(reviewTargetId, attachmentId),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["trade-attachments", reviewTargetId] }),
  });

  const firstTakeProfit = firstTakeProfitPrice(trade);
  const entry = journalEntryPrice(trade);
  const originalStopLoss = metaNumber(trade.metadata, "initial_stop_loss") ?? trade.stop_loss;
  const currentStopLoss = metaNumber(trade.metadata, "current_stop_loss") ?? trade.stop_loss;
  const stopWasMoved = originalStopLoss !== null && currentStopLoss !== null
    && Math.abs(originalStopLoss - currentStopLoss) > 1e-6;
  const rr = firstTakeProfit !== null && entry !== null && originalStopLoss !== null && entry !== originalStopLoss
    ? Math.abs((firstTakeProfit - entry) / (entry - originalStopLoss))
    : null;
  const lifecycleStatus = tradeLifecycleStatus(trade);

  const updateStrategy = (key: keyof StrategyReview, value: string | string[]) => {
    setStrategyReview((current) => ({ ...current, [key]: value }));
    setDirty(true);
  };
  const updateOperator = (key: keyof OperatorReview, value: string | string[] | number | undefined) => {
    setOperatorReview((current) => ({ ...current, [key]: value }));
    setDirty(true);
  };

  const captureChart = async () => {
    const node = document.querySelector("[data-chart-capture-root='true']");
    if (!(node instanceof HTMLElement)) {
      return;
    }
    const imageData = await toPng(node, { cacheBust: true, pixelRatio: 1, backgroundColor: "#080b10" });
    await uploadMutation.mutateAsync({ imageData, caption: "Chart review snapshot" });
  };

  const uploadFile = async (file: File | null) => {
    if (!file) return;
    const imageData = await fileToDataUrl(file);
    await uploadMutation.mutateAsync({ imageData, caption: file.name });
  };

  return (
    <div className="flex h-full min-w-0 flex-col border-l border-ink-700 bg-ink-900 text-slate-100">
      <div className="flex items-center justify-between border-b border-ink-700 px-4 py-3">
        <div className="min-w-0 pr-3">
          <div className="truncate text-sm font-semibold">{displayPlaybook(trade.playbook)}</div>
          <div className="truncate text-xs text-slate-500">{trade.id}</div>
        </div>
        <button onClick={onClose} className="flex-shrink-0 text-slate-500 hover:text-slate-300" type="button" aria-label="Close trade details">
          <X size={16} />
        </button>
      </div>

      <div className="flex-1 space-y-5 overflow-y-auto p-3 sm:p-4">
        <InfoSection title="Bot Decision" rows={[
          ["Account", trade.account_label || "Default"],
          ["Status", tradeLifecycleLabel(lifecycleStatus)],
          ...(trade.manual_ai_expires_at ? [["Limit expires", fmt(trade.manual_ai_expires_at)] as [string, string]] : []),
          ["Direction", trade.direction ?? trade.side],
          ...(metaVal(trade.metadata, "recovery_direction") !== "-" ? [[
            LINE_REACTION_LABEL, `Recovery ${metaVal(trade.metadata, "recovery_direction").toUpperCase()} → ${metaVal(trade.metadata, "execution_direction") === "long" ? "BUY" : "SELL"} Market`,
          ] as [string, string]] : []),
          ["Entry", entry?.toFixed(2) ?? "-"],
          ...(!trade.opened_at ? [["Placed", fmt(trade.created_at ?? null)] as [string, string]] : []),
          ["Volume", `${trade.quantity.toLocaleString("en", { maximumFractionDigits: 4 })} lot`],
          ["Original Stop Loss", originalStopLoss?.toFixed(2) ?? "-"],
          ...(stopWasMoved ? [["Current Stop Loss", currentStopLoss?.toFixed(2) ?? "-"] as [string, string]] : []),
          ["Take Profit", takeProfitPrices(trade).map((price) => price.toFixed(2)).join(" / ") || "-"],
          ["Close Price", trade.close_price?.toFixed(2) ?? "-"],
          ["R:R", rr !== null ? `1:${rr.toFixed(2)}` : "-"],
          ["PnL (R)", trade.pnl_r !== null ? `${trade.pnl_r >= 0 ? "+" : ""}${trade.pnl_r.toFixed(2)}R` : "-"],
          ["Opened", fmt(trade.opened_at)],
          ["Closed", fmt(trade.closed_at)],
          ["Zone Type", metaVal(trade.metadata, "zone_type")],
          ["Reaction", metaVal(trade.metadata, "zone_reaction_state")],
          ["Stop Source", metaVal(trade.metadata, "stop_source")],
          ["Session", metaVal(trade.metadata, "session")],
        ]} pnlR={trade.pnl_r} />

        <AccountExecutions group={group} />

        <ScreenshotsSection
          attachments={attachmentsQuery.data ?? []}
          canCapture={document.querySelector("[data-chart-capture-root='true']") instanceof HTMLElement}
          loading={attachmentsQuery.isLoading}
          uploading={uploadMutation.isPending}
          deletingId={deleteMutation.variables ?? null}
          onCapture={() => captureChart().catch(() => undefined)}
          onUpload={uploadFile}
          onDelete={(attachment) => deleteMutation.mutate(attachment.id)}
        />

        <ReviewBasics
          grade={grade}
          verdict={verdict}
          mistakeTags={tags}
          shouldTrade={shouldTrade}
          onGrade={(value) => { setGrade(value); setDirty(true); }}
          onVerdict={(value) => { setVerdict(value); setDirty(true); }}
          onMistakeTag={(value) => { setTags((current) => toggleListValue(current, value)); setDirty(true); }}
          onShouldTrade={(value) => { setShouldTrade(value); setDirty(true); }}
        />

        <StructuredReviewSection
          title="Strategy Review"
          selects={STRATEGY_SELECTS}
          values={strategyReview}
          onChange={(key, value) => updateStrategy(key as keyof StrategyReview, value)}
          tags={STRATEGY_TAGS}
          selectedTags={strategyReview.strategy_tags ?? []}
          onToggleTag={(tag) => updateStrategy("strategy_tags", toggleListValue(strategyReview.strategy_tags, tag))}
        />

        <OperatorReviewSection
          values={operatorReview}
          onChange={updateOperator}
          selectedTags={operatorReview.operator_tags ?? []}
          onToggleTag={(tag) => updateOperator("operator_tags", toggleListValue(operatorReview.operator_tags, tag))}
        />

        <div>
          <div className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-500">Post Trade Notes</div>
          <textarea
            rows={4}
            value={comment}
            onChange={(event) => { setComment(event.target.value); setDirty(true); }}
            placeholder="Notes about this trade..."
            className="w-full resize-none rounded border border-ink-700 bg-ink-950 px-3 py-2 text-xs text-slate-200 placeholder-slate-600 focus:border-blue-500 focus:outline-none"
          />
        </div>

        <button
          onClick={() => saveMutation.mutate()}
          disabled={!dirty || saveMutation.isPending}
          className="w-full rounded bg-blue-600 px-3 py-2 text-xs font-semibold text-white transition-colors hover:bg-blue-500 disabled:opacity-40"
          type="button"
        >
          {saveMutation.isPending ? "Saving..." : "Save Review"}
        </button>
        {saveMutation.isError ? <div className="text-xs text-red-400">Failed to save review.</div> : null}
      </div>
    </div>
  );
}

function InfoSection({ title, rows, pnlR }: { title: string; rows: Array<[string, string]>; pnlR?: number | null }) {
  return (
    <div>
      <div className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-500">{title}</div>
      <div className="grid grid-cols-1 gap-x-4 gap-y-1 text-xs sm:grid-cols-2">
        {rows.map(([key, value]) => (
          <div key={key} className="flex min-w-0 justify-between gap-3 py-0.5">
            <span className="flex-shrink-0 text-slate-500">{key}</span>
            <span className={`min-w-0 break-words text-right font-medium ${key === "PnL (R)" ? (pnlR ?? 0) >= 0 ? "text-green-400" : "text-red-400" : "text-slate-300"}`}>
              {value}
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}

function AccountExecutions({ group }: { group: TradeReviewGroup }) {
  const executions = groupAccountExecutions(group);
  if (executions.length <= 1) return null;
  return (
    <div>
      <div className="mb-2 flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-500">
        <Users size={14} className="text-cyan-300" /> Account executions
        <span className="rounded-full bg-cyan-400/10 px-1.5 py-0.5 text-[10px] text-cyan-200">{executions.length} accounts</span>
      </div>
      <div className="grid gap-2 sm:grid-cols-2">
        {executions.map((execution) => (
          <div key={execution.id} className="rounded-md border border-ink-700 bg-ink-950/70 p-2.5">
            <div className="mb-2 flex items-center justify-between gap-2">
              <span className={`min-w-0 truncate rounded border px-1.5 py-0.5 text-[11px] font-semibold ${accountBadgeClass(execution.account_label || "Default")}`}>
                {execution.account_label || "Default"}
              </span>
              <span className={`text-sm font-bold tabular-nums ${(execution.pnl_r ?? 0) >= 0 ? "text-green-400" : "text-red-400"}`}>
                {execution.pnl_r !== null ? `${execution.pnl_r >= 0 ? "+" : ""}${execution.pnl_r.toFixed(2)}R` : "--"}
              </span>
            </div>
            <div className="grid grid-cols-2 gap-x-3 gap-y-1 text-[11px]">
              <span className="text-slate-600">Volume</span><span className="text-right text-slate-300">{execution.quantity.toLocaleString("en", { maximumFractionDigits: 4 })} lot</span>
              <span className="text-slate-600">Entry</span><span className="text-right text-slate-300">{journalEntryPrice(execution)?.toFixed(2) ?? "-"}</span>
              <span className="text-slate-600">Close</span><span className="text-right text-slate-300">{execution.close_price?.toFixed(2) ?? "-"}</span>
            </div>
          </div>
        ))}
      </div>
      <div className="mt-2 text-[11px] leading-relaxed text-slate-600">One shared review applies to this setup; account execution results remain separate.</div>
    </div>
  );
}

function ReviewBasics(props: {
  grade: string;
  verdict: string;
  mistakeTags: string[];
  shouldTrade: string;
  onGrade: (value: string) => void;
  onVerdict: (value: string) => void;
  onMistakeTag: (value: string) => void;
  onShouldTrade: (value: string) => void;
}) {
  return (
    <div>
      <div className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-500">Review Basics</div>
      <div className="mb-3">
        <div className="mb-1 text-xs text-slate-500">Grade</div>
        <div className="flex gap-1">
          {GRADES.map((grade) => (
            <button
              key={grade}
              onClick={() => props.onGrade(props.grade === grade ? "" : grade)}
              className={`h-8 w-8 rounded text-xs font-bold transition-colors ${props.grade === grade ? "bg-blue-600 text-white" : "border border-ink-700 text-slate-500 hover:border-slate-500"}`}
              type="button"
            >
              {grade}
            </button>
          ))}
        </div>
      </div>
      <ButtonGroup label="Verdict" values={VERDICTS} selected={props.verdict} onSelect={props.onVerdict} />
      <TagGroup label="Mistake Tags" tags={MISTAKE_OPTIONS} selected={props.mistakeTags} onToggle={props.onMistakeTag} danger />
      <ButtonGroup label="Trade again?" values={SHOULD_TRADE_AGAIN} selected={props.shouldTrade} onSelect={props.onShouldTrade} />
    </div>
  );
}

function StructuredReviewSection(props: {
  title: string;
  selects: Array<[string, string, string[]]>;
  values: Record<string, unknown>;
  onChange: (key: string, value: string) => void;
  tags: string[];
  selectedTags: string[];
  onToggleTag: (tag: string) => void;
}) {
  return (
    <div>
      <div className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-500">{props.title}</div>
      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
        {props.selects.map(([key, label, options]) => (
          <label key={key} className="block">
            <span className="mb-1 block text-xs text-slate-500">{label}</span>
            <select
              value={String(props.values[key] ?? "")}
              onChange={(event) => props.onChange(key, event.target.value)}
              className="w-full rounded border border-ink-700 bg-ink-950 px-2 py-1.5 text-xs text-slate-200"
            >
              <option value="">-</option>
              {options.map((option) => <option key={option} value={option}>{option.replace(/_/g, " ")}</option>)}
            </select>
          </label>
        ))}
      </div>
      <TagGroup label="Strategy Tags" tags={props.tags} selected={props.selectedTags} onToggle={props.onToggleTag} />
    </div>
  );
}

function OperatorReviewSection(props: {
  values: OperatorReview;
  onChange: (key: keyof OperatorReview, value: string | string[] | number | undefined) => void;
  selectedTags: string[];
  onToggleTag: (tag: string) => void;
}) {
  return (
    <div>
      <StructuredReviewSection
        title="Operator Review"
        selects={OPERATOR_SELECTS}
        values={props.values as Record<string, unknown>}
        onChange={(key, value) => props.onChange(key as keyof OperatorReview, value)}
        tags={OPERATOR_TAGS}
        selectedTags={props.selectedTags}
        onToggleTag={props.onToggleTag}
      />
      <div className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-3">
        {[
          ["emotion_score", "Emotion"],
          ["confidence_before", "Conf before"],
          ["confidence_after", "Conf after"],
        ].map(([key, label]) => (
          <label key={key} className="block">
            <span className="mb-1 block text-xs text-slate-500">{label}</span>
            <input
              type="number"
              min={1}
              max={5}
              value={Number(props.values[key as keyof OperatorReview] ?? "") || ""}
              onChange={(event) => props.onChange(key as keyof OperatorReview, event.target.value ? Number(event.target.value) : undefined)}
              className="w-full rounded border border-ink-700 bg-ink-950 px-2 py-1.5 text-xs text-slate-200"
            />
          </label>
        ))}
      </div>
    </div>
  );
}

function ButtonGroup({ label, values, selected, onSelect }: { label: string; values: string[]; selected: string; onSelect: (value: string) => void }) {
  return (
    <div className="mb-3">
      <div className="mb-1 text-xs text-slate-500">{label}</div>
      <div className="flex flex-wrap gap-1">
        {values.map((value) => (
          <button
            key={value}
            onClick={() => onSelect(value)}
            className={`rounded px-2 py-1 text-xs transition-colors ${selected === value ? "bg-blue-600/30 text-blue-300 ring-1 ring-blue-500" : "border border-ink-700 text-slate-500 hover:border-slate-500"}`}
            type="button"
          >
            {value.replace(/_/g, " ")}
          </button>
        ))}
      </div>
    </div>
  );
}

function TagGroup(props: { label: string; tags: string[]; selected: string[]; onToggle: (tag: string) => void; danger?: boolean }) {
  return (
    <div className="mt-3">
      <div className="mb-1 text-xs text-slate-500">{props.label}</div>
      <div className="flex flex-wrap gap-1">
        {props.tags.map((tag) => {
          const active = props.selected.includes(tag);
          return (
            <button
              key={tag}
              onClick={() => props.onToggle(tag)}
              className={`rounded px-2 py-0.5 text-xs transition-colors ${active ? props.danger ? "bg-red-600/30 text-red-300 ring-1 ring-red-500" : "bg-cyan-600/25 text-cyan-200 ring-1 ring-cyan-500" : "border border-ink-700 text-slate-500 hover:border-slate-500"}`}
              type="button"
            >
              {tag.replace(/_/g, " ")}
            </button>
          );
        })}
      </div>
    </div>
  );
}

function ScreenshotsSection(props: {
  attachments: TradeReviewAttachment[];
  canCapture: boolean;
  loading: boolean;
  uploading: boolean;
  deletingId: string | null;
  onCapture: () => void;
  onUpload: (file: File | null) => void;
  onDelete: (attachment: TradeReviewAttachment) => void;
}) {
  const [preview, setPreview] = useState<TradeReviewAttachment | null>(null);

  useEffect(() => {
    if (!preview) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") setPreview(null);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [preview]);

  return (
    <div className="rounded-lg border border-ink-700 bg-ink-950/55 p-3">
      <div className="mb-3 flex flex-wrap items-start justify-between gap-2">
        <div>
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-400">
            <ImageIcon size={14} className="text-cyan-300" /> Chart screenshots
            {props.attachments.length > 0 ? (
              <span className="rounded-full bg-cyan-400/10 px-1.5 py-0.5 text-[10px] text-cyan-200">{props.attachments.length}</span>
            ) : null}
          </div>
          <div className="mt-1 text-[11px] text-slate-600">Click an image to inspect the setup at full size.</div>
        </div>
        <div className="flex flex-wrap gap-1">
          <button
            onClick={props.onCapture}
            disabled={props.uploading || !props.canCapture}
            className="inline-flex items-center gap-1 rounded border border-ink-700 px-2 py-1 text-xs text-slate-300 hover:border-cyan-500 disabled:opacity-40"
            title={props.canCapture ? "Capture current chart viewport" : "Open the trade from Chart to capture the chart viewport"}
            type="button"
          >
            <Camera size={13} /> Capture Chart
          </button>
          <label className="inline-flex cursor-pointer items-center gap-1 rounded border border-ink-700 px-2 py-1 text-xs text-slate-300 hover:border-cyan-500">
            <Upload size={13} /> Upload
            <input
              type="file"
              accept="image/png"
              className="hidden"
              onChange={(event) => props.onUpload(event.target.files?.[0] ?? null)}
            />
          </label>
        </div>
      </div>
      {props.loading ? <div className="text-xs text-slate-600">Loading screenshots...</div> : null}
      {!props.loading && props.attachments.length === 0 ? (
        <div className="flex min-h-36 flex-col items-center justify-center rounded-md border border-dashed border-ink-700 bg-ink-900/40 px-4 text-center">
          <ImageIcon size={22} className="mb-2 text-slate-700" />
          <div className="text-xs font-medium text-slate-400">No chart screenshot yet</div>
          <div className="mt-1 max-w-72 text-[11px] leading-relaxed text-slate-600">Capture the current chart or upload a PNG to keep the trade context with this review.</div>
        </div>
      ) : null}
      <div className="grid grid-cols-1 gap-3">
        {props.attachments.map((attachment) => (
          <div key={attachment.id} className="group overflow-hidden rounded-md border border-ink-700 bg-ink-950 transition hover:border-cyan-500/60">
            <button
              className="relative block w-full bg-black/30 text-left"
              onClick={() => setPreview(attachment)}
              type="button"
              aria-label={`Open ${attachment.caption || "trade screenshot"} full size`}
            >
              <AuthenticatedImage attachment={attachment} className="aspect-video w-full object-contain" />
              <span className="absolute right-2 top-2 inline-flex items-center gap-1 rounded bg-black/70 px-2 py-1 text-[10px] font-medium text-slate-200 opacity-0 backdrop-blur transition group-hover:opacity-100 group-focus-within:opacity-100">
                <Maximize2 size={11} /> View full size
              </span>
            </button>
            <div className="flex items-center justify-between gap-3 border-t border-ink-700 px-2.5 py-2">
              <div className="min-w-0 truncate text-[11px] text-slate-400">{attachment.caption || attachment.kind}</div>
              <button
                onClick={() => props.onDelete(attachment)}
                disabled={props.deletingId === attachment.id}
                className="flex-shrink-0 rounded p-1 text-slate-600 transition hover:bg-red-500/10 hover:text-red-300 disabled:opacity-40"
                type="button"
                aria-label="Delete screenshot"
              >
                <Trash2 size={13} />
              </button>
            </div>
          </div>
        ))}
      </div>
      {preview ? (
        <div
          className="fixed inset-0 z-[100] flex items-center justify-center bg-black/90 p-3 backdrop-blur-sm sm:p-6"
          role="dialog"
          aria-modal="true"
          aria-label="Chart screenshot preview"
          onMouseDown={(event) => {
            if (event.currentTarget === event.target) setPreview(null);
          }}
        >
          <div className="flex max-h-full w-full max-w-[1600px] flex-col overflow-hidden rounded-lg border border-ink-700 bg-ink-950 shadow-2xl">
            <div className="flex items-center justify-between gap-4 border-b border-ink-700 px-3 py-2.5 sm:px-4">
              <div className="min-w-0">
                <div className="truncate text-sm font-semibold text-slate-200">{preview.caption || "Chart screenshot"}</div>
                <div className="text-[11px] text-slate-600">Press Esc or click outside to close</div>
              </div>
              <button
                className="rounded-md border border-ink-700 p-2 text-slate-400 transition hover:border-slate-500 hover:bg-white/5 hover:text-white"
                onClick={() => setPreview(null)}
                type="button"
                aria-label="Close screenshot preview"
              >
                <X size={17} />
              </button>
            </div>
            <div className="flex min-h-0 flex-1 items-center justify-center overflow-auto bg-black/40 p-2 sm:p-4">
              <AuthenticatedImage attachment={preview} className="max-h-[calc(100vh-8rem)] max-w-full object-contain" />
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}

function AuthenticatedImage({ attachment, className }: { attachment: TradeReviewAttachment; className?: string }) {
  const imageQuery = useQuery({
    queryKey: ["trade-attachment-image", attachment.id],
    queryFn: async () => {
      const response = await authFetch(attachment.file_url);
      if (!response.ok) throw new Error("Image failed");
      return URL.createObjectURL(await response.blob());
    },
    staleTime: 60_000,
  });
  if (!imageQuery.data) return <div className={`${className ?? "h-40 w-full"} animate-pulse bg-ink-800`} />;
  return <img src={imageQuery.data} alt={attachment.caption || "Trade screenshot"} className={className ?? "h-40 w-full object-contain"} />;
}

function FilterBar({
  filters,
  accounts,
  playbooks,
  statusCounts,
  onChange,
  accountsOnly = false,
}: {
  filters: Filters;
  accounts: string[];
  playbooks: string[];
  statusCounts: Record<TradeLifecycleStatus, number>;
  onChange: (f: Filters) => void;
  accountsOnly?: boolean;
}) {
  const accountMenu = useRef<HTMLDetailsElement>(null);
  useEffect(() => {
    function dismissAccountMenu(event: PointerEvent) {
      const menu = accountMenu.current;
      if (menu?.open && !menu.contains(event.target as Node)) menu.open = false;
    }
    window.addEventListener("pointerdown", dismissAccountMenu);
    return () => window.removeEventListener("pointerdown", dismissAccountMenu);
  }, []);

  const set = <K extends keyof Filters>(key: K, val: Filters[K]) => onChange({ ...filters, [key]: val });
  const btnCls = (active: boolean) =>
    `rounded px-2 py-1 text-xs transition-colors ${active ? "bg-blue-600/30 text-blue-300 ring-1 ring-blue-500" : "text-slate-500 hover:text-slate-300"}`;
  const { accounts: selectedAccounts, ...otherFilters } = filters;
  const accountSummary = selectedAccounts.length === 0
    ? "All accounts"
    : selectedAccounts.length === 1 ? selectedAccounts[0] : `${selectedAccounts.length} accounts selected`;
  const activeCount = Number(selectedAccounts.length > 0)
    + (accountsOnly ? 0 : Object.entries(otherFilters).filter(([key, value]) => value !== DEFAULT_FILTERS[key as keyof Filters]).length);
  // Keep the filter bar resilient while Vite swaps component versions during HMR.
  // The production render always provides statusCounts, but an older mounted caller
  // can briefly omit the new prop during a hot update.
  const safeStatusCounts = statusCounts ?? ({} as Partial<Record<TradeLifecycleStatus, number>>);
  const totalStatuses = Object.values(safeStatusCounts).reduce((sum, count) => sum + (count ?? 0), 0);

  return (
    <div className="space-y-3 border-b border-ink-700 bg-ink-900 px-4 py-3">
      <div className="flex items-center justify-between gap-3">
        <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-[0.14em] text-slate-400">
          <SlidersHorizontal size={14} className="text-cyan-300" /> Filters
          {activeCount > 0 ? <span className="rounded-full bg-cyan-400/15 px-1.5 py-0.5 text-[10px] text-cyan-200">{activeCount} active</span> : null}
        </div>
        <button
          className="inline-flex items-center gap-1 rounded px-2 py-1 text-xs text-slate-500 transition hover:bg-white/5 hover:text-slate-300 disabled:opacity-30"
          disabled={activeCount === 0}
          onClick={() => onChange(accountsOnly ? { ...filters, accounts: [] } : DEFAULT_FILTERS)}
          type="button"
        >
          <RotateCcw size={12} /> Reset
        </button>
      </div>

      <div className="grid gap-3 lg:grid-cols-2 2xl:grid-cols-[minmax(0,0.7fr)_minmax(0,0.8fr)_minmax(0,1.6fr)]">
        <div className="min-w-0">
          <div id="journal-account-label" className="mb-1.5 text-[10px] font-semibold uppercase tracking-wider text-slate-600">Account</div>
          <details
            ref={accountMenu}
            className="relative"
            onKeyDown={(event) => {
              if (event.key !== "Escape" || !event.currentTarget.open) return;
              event.stopPropagation();
              event.currentTarget.open = false;
              event.currentTarget.querySelector("summary")?.focus();
            }}
          >
            <summary
              aria-labelledby="journal-account-label journal-account-selection"
              className="flex min-h-9 cursor-pointer list-none items-center justify-between gap-2 rounded border border-ink-700 bg-ink-950 px-2.5 text-xs text-slate-200 hover:border-slate-500 focus-visible:outline focus-visible:outline-2 focus-visible:outline-cyan-300 [&::-webkit-details-marker]:hidden"
            >
              <span id="journal-account-selection" className="truncate">{accountSummary}</span>
              <ChevronDown size={14} className="shrink-0 text-slate-400" aria-hidden="true" />
            </summary>
            <div className="absolute z-30 mt-1 max-h-60 w-full min-w-44 overflow-y-auto rounded border border-ink-700 bg-ink-900 p-1 shadow-lg">
              <button
                className={`block min-h-9 w-full rounded px-2 text-left text-xs hover:bg-white/5 ${selectedAccounts.length === 0 ? "text-cyan-200" : "text-slate-300"}`}
                onClick={() => set("accounts", [])}
                type="button"
              >All accounts</button>
              {accounts.map((account) => (
                <label key={account} className="flex min-h-9 cursor-pointer items-center gap-2 rounded px-2 py-1 text-xs text-slate-200 hover:bg-white/5">
                  <input
                    className="shrink-0 accent-cyan-400"
                    type="checkbox"
                    checked={selectedAccounts.includes(account)}
                    onChange={(event) => set("accounts", event.currentTarget.checked
                      ? [...selectedAccounts, account]
                      : selectedAccounts.filter((label) => label !== account))}
                  />
                  <span className="break-words">{account}</span>
                </label>
              ))}
            </div>
          </details>
        </div>
        <div className={accountsOnly ? "hidden" : "min-w-0"}>
          <div className="mb-1.5 text-[10px] font-semibold uppercase tracking-wider text-slate-600">Playbook</div>
          <div className="flex flex-wrap gap-1.5">
            <button className={btnCls(filters.playbook === "all")} onClick={() => set("playbook", "all")} type="button">All playbooks</button>
            {playbooks.map((playbook) => (
              <button
                key={playbook}
                className={btnCls(filters.playbook === playbook)}
                onClick={() => set("playbook", playbook)}
                title={displayPlaybook(playbook)}
                type="button"
              >
                {displayPlaybook(playbook, playbook.replace(/_/g, " "))}
              </button>
            ))}
          </div>
        </div>
        <div className={accountsOnly ? "hidden" : "min-w-0"}>
          <div className="mb-1.5 text-[10px] font-semibold uppercase tracking-wider text-slate-600">Order lifecycle</div>
          <div className="flex flex-wrap gap-1.5">
            {STATUS_FILTERS.map(({ value, label }) => {
              const count = value === "all" ? totalStatuses : (safeStatusCounts[value] ?? 0);
              const active = filters.status === value;
              return (
                <button
                  key={value}
                  className={`whitespace-nowrap rounded border px-2 py-1 text-xs transition ${value === "all" ? "border-ink-600" : tradeLifecycleBadgeClass(value)} ${active ? "ring-1 ring-cyan-300 brightness-125" : "opacity-60 hover:opacity-100"}`}
                  onClick={() => onChange({
                    ...filters,
                    status: value,
                    outcome: value === "pending" || value === "open" ? "all" : filters.outcome,
                  })}
                  type="button"
                >
                  {label} <span className="ml-1 tabular-nums opacity-60">{count}</span>
                </button>
              );
            })}
          </div>
        </div>
      </div>

      <div className={accountsOnly ? "hidden" : "flex flex-wrap items-center gap-x-4 gap-y-2 border-t border-ink-700/60 pt-2"}>
        {[
          ["outcome", "Outcome", [["all", "All"], ["win", "Win"], ["loss", "Loss"], ["breakeven", "Break even"]]],
          ["direction", "Direction", [["all", "All"], ["long", "Long"], ["short", "Short"]]],
          ["reviewed", "Reviewed", [["all", "All"], ["yes", "Yes"], ["no", "No"]]],
        ].map(([key, label, options]) => (
          <div key={String(key)} className="flex items-center gap-1">
            <span className="text-xs text-slate-600">{String(label)}</span>
            {(options as string[][]).map(([value, optionLabel]) => (
              <button key={value} className={btnCls(filters[key as keyof Filters] === value)} onClick={() => set(key as keyof Filters, value)} type="button">{optionLabel}</button>
            ))}
          </div>
        ))}
      </div>
    </div>
  );
}

function TradeRow({ trade, group, showGroupContext, selected, onClick }: {
  trade: TradeOrder;
  group: TradeReviewGroup;
  showGroupContext: boolean;
  selected: boolean;
  onClick: () => void;
}) {
  const reviewed = isTradeReviewComplete(group.review);
  const accountLabel = trade.account_label || "Default";
  const accountExecutions = groupAccountExecutions(group);
  const lifecycleStatus = tradeLifecycleStatus(trade);
  const takeProfits = takeProfitPrices(trade);
  const originalStopLoss = metaNumber(trade.metadata, "initial_stop_loss") ?? trade.stop_loss;
  const currentStopLoss = metaNumber(trade.metadata, "current_stop_loss") ?? trade.stop_loss;
  const stopWasMoved = originalStopLoss !== null && currentStopLoss !== null
    && Math.abs(originalStopLoss - currentStopLoss) > 1e-6;
  return (
    <tr
      onClick={onClick}
      className={`cursor-pointer border-b border-ink-700/50 text-xs transition-colors ${selected ? "bg-blue-600/10" : "hover:bg-ink-800"}`}
    >
      <td className="whitespace-nowrap px-3 py-2 text-slate-400">{fmt(journalOrderTime(trade))}</td>
      <td className="whitespace-nowrap px-3 py-2">
        <span
          className={`inline-block max-w-40 truncate rounded border px-1.5 py-0.5 align-middle text-[11px] font-semibold ${accountBadgeClass(accountLabel)}`}
          title={accountLabel}
        >
          {accountLabel}
        </span>
        {showGroupContext && accountExecutions.length > 1 ? (
          <span className="ml-1.5 inline-flex items-center gap-1 rounded bg-cyan-400/10 px-1.5 py-0.5 text-[10px] font-semibold text-cyan-200" title={accountExecutions.map((item) => item.account_label).join(", ")}>
            <Users size={10} /> {accountExecutions.length}
          </span>
        ) : null}
      </td>
      <td className="px-3 py-2 text-slate-300">{displayPlaybook(trade.playbook)}</td>
      <td className={`px-3 py-2 font-medium ${trade.direction === "long" || trade.side === "buy" ? "text-green-400" : "text-red-400"}`}>
        {trade.direction ?? trade.side}
      </td>
      <td className="whitespace-nowrap px-3 py-2">
        <span className={`inline-flex rounded border px-1.5 py-0.5 text-[10px] font-semibold ${tradeLifecycleBadgeClass(lifecycleStatus)}`}>
          {tradeLifecycleLabel(lifecycleStatus)}
        </span>
      </td>
      <td className="whitespace-nowrap px-3 py-2 text-right tabular-nums text-slate-400">
        {trade.quantity.toLocaleString("en", { maximumFractionDigits: 4 })}
      </td>
      <td className="px-3 py-2 text-slate-400">{journalEntryPrice(trade)?.toFixed(2) ?? "-"}</td>
      <td className="whitespace-nowrap px-3 py-2 text-slate-400" title={stopWasMoved ? `Original ${originalStopLoss?.toFixed(2)} · Current ${currentStopLoss?.toFixed(2)}` : "Original Stop Loss"}>
        {originalStopLoss?.toFixed(2) ?? "-"}
        {stopWasMoved ? <span className="ml-1 text-[10px] text-cyan-300">→ {currentStopLoss?.toFixed(2)}</span> : null}
      </td>
      <td className="whitespace-nowrap px-3 py-2 text-slate-400">{takeProfits.map((price) => price.toFixed(2)).join(" / ") || "-"}</td>
      <td className="whitespace-nowrap px-3 py-2 text-slate-400">{trade.close_price?.toFixed(2) ?? "-"}</td>
      <td className="whitespace-nowrap px-3 py-2 text-right font-semibold">
        {showGroupContext ? accountExecutions.map((execution) => (
          <span key={execution.id} className={`ml-2 ${execution.pnl_r !== null ? execution.pnl_r >= 0 ? "text-green-400" : "text-red-400" : "text-slate-500"}`} title={execution.account_label}>
            <span className="mr-0.5 text-[9px] text-slate-600">{execution.account_label.toLowerCase().includes("ftmo") ? "F" : execution.account_label.slice(0, 1).toUpperCase()}</span>
            {execution.pnl_r !== null ? `${execution.pnl_r >= 0 ? "+" : ""}${execution.pnl_r.toFixed(2)}R` : "--"}
          </span>
        )) : (
          <span className={trade.pnl_r !== null ? trade.pnl_r >= 0 ? "text-green-400" : "text-red-400" : "text-slate-500"}>
            {trade.pnl_r !== null ? `${trade.pnl_r >= 0 ? "+" : ""}${trade.pnl_r.toFixed(2)}R` : "--"}
          </span>
        )}
      </td>
      <td className="px-3 py-2 text-center">
        {reviewed ? (
          <span className="rounded bg-cyan-600/25 px-1.5 py-0.5 text-xs font-bold text-cyan-200">done</span>
        ) : (
          <span className="text-slate-700">-</span>
        )}
      </td>
    </tr>
  );
}

function PatternsTab({ accounts }: { accounts: string[] }) {
  const selected = [...accounts].sort();
  const { data, isLoading, isError } = useQuery({
    queryKey: ["journal-patterns", false, selected],
    queryFn: () => fetchJournalPatterns(false, selected),
    staleTime: 30_000,
  });
  const groups = data?.groups ?? {};
  const tables: Array<[string, JournalPatternRow[]]> = [
    ["Strategy Tags", groups.strategy_tags ?? []],
    ["Operator Action", groups.operator_action ?? []],
    ["Operator State", groups.operator_state ?? []],
    ["Followed Plan", groups.followed_plan ?? []],
    ["Zone Type", groups.zone_type ?? []],
    ["Reaction V2", groups.reaction_v2 ?? []],
    ["Stop Source", groups.stop_source ?? []],
  ];
  if (isLoading) return <div className="p-4 text-sm text-slate-500">Loading patterns...</div>;
  if (isError) return <div role="alert" className="p-4 text-sm text-red-400">Failed to load patterns.</div>;
  return (
    <div className="grid grid-cols-1 gap-4 p-4 xl:grid-cols-2">
      {tables.map(([title, rows]) => (
        <div key={title}>
          <div className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-500">{title}</div>
          <table className="w-full overflow-hidden rounded border border-ink-700 text-xs">
            <thead className="bg-ink-900 text-slate-500">
              <tr>
                <th className="px-3 py-2 text-left font-normal">Group</th>
                <th className="px-3 py-2 text-right font-normal">Trades</th>
                <th className="px-3 py-2 text-right font-normal">Win%</th>
                <th className="px-3 py-2 text-right font-normal">Total R</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.key} className="border-t border-ink-700/70">
                  <td className="px-3 py-2 text-slate-300">{row.key.replace(/_/g, " ")}</td>
                  <td className="px-3 py-2 text-right text-slate-400">{row.trades}</td>
                  <td className="px-3 py-2 text-right text-slate-400">{Math.round(row.win_rate * 100)}%</td>
                  <td className={`px-3 py-2 text-right font-semibold ${row.total_r >= 0 ? "text-green-400" : "text-red-400"}`}>
                    {row.total_r >= 0 ? "+" : ""}{row.total_r.toFixed(2)}R
                  </td>
                </tr>
              ))}
              {rows.length === 0 ? (
                <tr><td colSpan={4} className="px-3 py-6 text-center text-slate-600">No data</td></tr>
              ) : null}
            </tbody>
          </table>
        </div>
      ))}
    </div>
  );
}

export function JournalPage({ weeklyReviewGate }: { weeklyReviewGate?: WeeklyReviewGateState }) {
  const [tab, setTab] = useState<JournalTab>(weeklyReviewGate?.active ? "queue" : "trades");
  const [filters, setFilters] = useState<Filters>(readJournalFilters);
  const [selectedRowId, setSelectedRowId] = useState<string | null>(null);
  const journalAccount = useNavigationStore((state) => state.journalAccount);
  const clearJournalAccount = useNavigationStore((state) => state.clearJournalAccount);
  const qc = useQueryClient();
  const reviewGateActive = weeklyReviewGate?.active === true;

  const { data, isLoading, isError } = useQuery({
    queryKey: JOURNAL_TRADE_QUERY_KEY,
    queryFn: ({ signal }) => fetchJournalTrades(signal),
    staleTime: 15_000,
  });
  const { data: registeredAccounts } = useQuery({
    queryKey: ["account-labels"],
    queryFn: fetchAccountLabels,
    staleTime: 15_000,
  });

  useEffect(() => {
    if (!journalAccount) return;
    setFilters({ ...DEFAULT_FILTERS, accounts: [journalAccount] });
    setSelectedRowId(null);
    setTab("trades");
    clearJournalAccount();
  }, [journalAccount, clearJournalAccount]);

  useEffect(() => {
    localStorage.setItem(JOURNAL_FILTERS_STORAGE_KEY, JSON.stringify(filters));
  }, [filters]);

  const allGroups = useMemo(() => groupTradesForReview(data?.trades ?? []), [data?.trades]);
  const requiredQueue = tab === "queue" && reviewGateActive;
  const activeFilters = requiredQueue ? DEFAULT_FILTERS : filters;
  const accountGroups = useMemo(
    () => filterTradeReviewGroupsByAccounts(allGroups, activeFilters.accounts),
    [allGroups, activeFilters.accounts],
  );
  const dueExecutions = new Set(weeklyReviewGate?.dueTrades.map((trade) => trade.id));
  const rows = accountGroups.flatMap((group) => {
    const reviewed = isTradeReviewComplete(group.review);
    if ((tab === "queue" || activeFilters.reviewed === "no") && reviewed) return [];
    if (activeFilters.reviewed === "yes" && !reviewed) return [];
    const matching = group.trades.filter((trade) => {
      if (activeFilters.playbook !== "all" && trade.playbook !== activeFilters.playbook) return false;
      if (activeFilters.direction !== "all" && trade.direction !== activeFilters.direction) return false;
      if (activeFilters.outcome === "win" && !(trade.pnl_r !== null && trade.pnl_r > 0)) return false;
      if (activeFilters.outcome === "loss" && !(trade.pnl_r !== null && trade.pnl_r < 0)) return false;
      if (activeFilters.outcome === "breakeven" && trade.pnl_r !== 0) return false;
      return tab !== "queue" || (trade.closed_at && trade.pnl_r !== null && (!requiredQueue || dueExecutions.has(trade.id)));
    });
    const displayed = tab === "queue" ? matching.slice(0, 1) : matching;
    return displayed.map((trade) => ({ id: tab === "queue" ? group.id : trade.id, group, trade: { ...trade, review: group.review } }));
  }).sort((a, b) => (journalOrderTime(b.trade) ?? "").localeCompare(journalOrderTime(a.trade) ?? ""));
  const accounts = useMemo(
    () => Array.from(new Set([
      ...(registeredAccounts ?? []),
      ...(data?.trades ?? []).map((trade) => trade.account_label || "Default"),
      ...filters.accounts,
    ])).sort(),
    [registeredAccounts, data?.trades, filters.accounts],
  );
  const playbooks = useMemo(
    () => Array.from(new Set((data?.trades ?? []).map((trade) => trade.playbook))).sort(),
    [data?.trades],
  );
  const statusCounts: Record<TradeLifecycleStatus, number> = { pending: 0, open: 0, closed: 0, expired: 0, cancelled: 0, failed: 0 };
  for (const row of rows) statusCounts[tradeLifecycleStatus(row.trade)] += 1;
  const visibleRows = rows.filter(({ trade }) => activeFilters.status === "all" || tradeLifecycleStatus(trade) === activeFilters.status);
  const selectedFresh = tab === "patterns" ? null : visibleRows.find((row) => row.id === selectedRowId);
  const title = reviewGateActive ? "Weekly Review Required" : "Trade Journal";

  return (
    <div className="relative flex h-full overflow-hidden bg-ink-950 text-slate-100">
      <div className={`flex min-w-0 flex-col ${selectedFresh ? "w-full xl:w-[54%]" : "w-full"} transition-all`}>
        <div className="border-b border-ink-700 bg-ink-900 px-4 py-3">
          <h1 className="text-sm font-semibold">{title}</h1>
          <div className="text-xs text-slate-500">{reviewGateActive ? `${weeklyReviewGate?.dueCount ?? visibleRows.length} trade setups need human review` : tab === "trades" ? `${visibleRows.length} orders` : tab === "queue" ? `${visibleRows.length} trade setups` : null}</div>
        </div>
        {reviewGateActive ? (
          <div className="border-b border-cyan-400/25 bg-cyan-400/[0.08] px-4 py-3 text-xs leading-relaxed text-cyan-50">
            Review due trades before returning to Chart or Dashboard. A grade, structured review field, or clear verdict with comment completes the gate.
          </div>
        ) : null}
        <div className="flex gap-1 border-b border-ink-700 bg-ink-900 px-4 py-2">
          {[
            ["trades", "Trades"],
            ["queue", "Review Queue"],
            ["patterns", "Patterns"],
          ].map(([value, label]) => (
            <button
              key={value}
              onClick={() => setTab(value as JournalTab)}
              className={`rounded px-3 py-1.5 text-xs font-medium ${tab === value ? "bg-cyan-500/15 text-cyan-200 ring-1 ring-cyan-500/50" : "text-slate-500 hover:text-slate-300"}`}
              type="button"
            >
              {label}
            </button>
          ))}
        </div>
        {tab === "patterns" ? (
          <>
            <FilterBar filters={filters} accounts={accounts} playbooks={playbooks} statusCounts={statusCounts} onChange={setFilters} accountsOnly />
            <div className="flex-1 overflow-auto"><PatternsTab accounts={filters.accounts} /></div>
          </>
        ) : (
          <>
            {requiredQueue ? null : <FilterBar filters={filters} accounts={accounts} playbooks={playbooks} statusCounts={statusCounts} onChange={setFilters} />}
            <div className="flex-1 overflow-auto">
              {isLoading ? (
                <div className="flex h-32 items-center justify-center text-sm text-slate-500">Loading...</div>
              ) : isError ? (
                <div role="alert" className="p-4 text-sm text-red-400">Failed to load trades.</div>
              ) : visibleRows.length === 0 ? (
                <div className="flex h-32 items-center justify-center text-sm text-slate-600">No matching orders</div>
              ) : (
                <table className="w-full min-w-[1140px]">
                  <thead>
                    <tr className="border-b border-ink-700 bg-ink-900 text-xs text-slate-500">
                      <th className="px-3 py-2 text-left font-normal">Date (UTC)</th>
                      <th className="px-3 py-2 text-left font-normal">{tab === "queue" ? "Accounts" : "Account"}</th>
                      <th className="px-3 py-2 text-left font-normal">Playbook</th>
                      <th className="px-3 py-2 text-left font-normal">Dir</th>
                      <th className="px-3 py-2 text-left font-normal">Status</th>
                      <th className="px-3 py-2 text-right font-normal">Volume (lot)</th>
                      <th className="px-3 py-2 text-left font-normal">Entry</th>
                      <th className="px-3 py-2 text-left font-normal">SL</th>
                      <th className="px-3 py-2 text-left font-normal">TP</th>
                      <th className="px-3 py-2 text-left font-normal">Close</th>
                      <th className="px-3 py-2 text-right font-normal">{tab === "queue" ? "PnL by account" : "PnL"}</th>
                      <th className="px-3 py-2 text-center font-normal">Review</th>
                    </tr>
                  </thead>
                  <tbody>
                    {visibleRows.map(({ id, group, trade }) => (
                      <TradeRow
                        key={id}
                        trade={trade}
                        group={group}
                        showGroupContext={tab === "queue"}
                        selected={selectedFresh?.id === id}
                        onClick={() => setSelectedRowId(selectedFresh?.id === id ? null : id)}
                      />
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          </>
        )}
      </div>

      {selectedFresh ? (
        <div className="fixed inset-0 z-50 w-full bg-ink-900 xl:static xl:z-auto xl:w-[46%] xl:min-w-[480px] xl:flex-shrink-0">
          <DetailPanel
            trade={selectedFresh.trade}
            group={selectedFresh.group}
            reviewTargetId={selectedFresh.group.review?.trade_order_id ?? allGroups.find((group) => group.id === selectedFresh.group.id)?.representative.id ?? selectedFresh.trade.id}
            onClose={() => setSelectedRowId(null)}
            onSaved={() => qc.invalidateQueries({ queryKey: ["journal-trades"] })}
          />
        </div>
      ) : null}
    </div>
  );
}
