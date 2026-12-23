import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowDownRight, ArrowUpRight, Crosshair, Check, History, RefreshCw, Sparkles } from "lucide-react";
import { useEffect, useState } from "react";
import {
  analyst,
  availableAt,
  blocked,
  session,
  distanceTo,
  toggleZone,
  zoneStyle,
  orderedAreas,
  visibleAreas,
  terminalState,
  type AreaOrder,
} from "../api/analyst";
import type { Area, Entry, Illustration, Job, Latest, Mode, Report, Scenario } from "../api/analyst";
import type { ChartPayload } from "../types";
import "./analyst.css";
import { AnalystStudy, ScoreForm, type Study } from "./AnalystStudy";

const local = (t: string) =>
  new Date(t).toLocaleString("vi-VN", {
    timeZone: "Asia/Ho_Chi_Minh",
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
const evidenceTime = (label: string) =>
  label.replace(/ · (\d{4}-\d{2}-\d{2}T[^ ]+)$/, (raw, stamp) =>
    Number.isFinite(Date.parse(stamp)) ? " · " + local(stamp) + " VN" : raw,
  );
const price = (n: number) => n.toFixed(3);
const bounds = (z: Area) => price(z.low) + " – " + price(z.high);
const name = (z: Area) => z.display_id || z.id;
const category = (z: Area) =>
  /^(M15|POC|VAH|VAL)|phiên/.test(z.reason)
    ? "Trong ngày"
    : /^(H4|D1)/.test(z.reason)
      ? "Khung lớn"
      : "Cấu trúc H1";
const zoneState: Record<string, string> = {
  tested: "Đã chạm",
  broken: "H1 đã đóng phá vùng",
  untested: "Chưa chạm từ sau công bố",
  unknown: "Chưa đủ nến",
};
function missingLabel(k: string) {
  if (k === "macro") return "Tùy chọn · Chưa tích hợp tin vĩ mô";
  if (k.endsWith(".gaps")) return k.split(".")[0] + " · Khoảng nghỉ chưa xác minh";
  if (k.endsWith(".ema200")) return k.split(".")[0] + " · Chưa đủ 200 nến liên tục";
  return (
    (
      {
        previous_day: "Thiếu ngày trước",
        previous_week: "Thiếu tuần trước",
        current_broker_day: "Thiếu profile hiện tại",
        previous_broker_day: "Thiếu profile trước",
      } as Record<string, string>
    )[k] || "Cần kiểm tra · " + k
  );
}
const active = (job?: Job | null) => job?.status === "queued" || job?.status === "running";
const states: Record<string, string> = {
  pending_data: "Đang chờ đồng bộ nến",
  incomplete: "Thiếu dữ liệu · không chấm điểm",
  waiting: "Đang chờ",
  approaching: "Đến gần",
  testing: "Chạm vùng",
  confirmed: "Xác nhận",
  completed: "Đạt mốc",
  invalidated: "Vô hiệu",
  expired: "Hết hạn",
  ambiguous: "Chưa rõ thứ tự",
};

export function TrackingStatus({
  tracking,
  ended,
}: {
  tracking: Report["tracking"][number];
  ended: boolean;
}) {
  const final = terminalState(tracking.state);
  const pending = ended && !final;
  return (
    <>
      <strong className="ai-status">
        {pending ? "Đã qua hạn · chờ đối chiếu" : states[tracking.state] || tracking.state}
        {final ? " · Lịch sử" : ""}
      </strong>
      {tracking.checkpoint && !final && (
        <small>
          Kịch bản đã xử lý đến {local(tracking.checkpoint)} VN
          {tracking.gap ? " · Thiếu nến" : " · Theo nến đóng"}
        </small>
      )}
    </>
  );
}

function useRead<T>(path: string, enabled: boolean, interval?: number) {
  return useQuery({
    queryKey: ["analyst", path],
    queryFn: ({ signal }) => analyst<T>(path, undefined, signal),
    enabled,
    retry: 1,
    refetchInterval: interval || false,
    staleTime: 10000,
    networkMode: "always",
  });
}

export function useAnalystPanel(
  enabled: boolean,
  chart: ChartPayload | undefined,
  jump: (at: string) => void,
  closeMobile: () => void,
) {
  const [source, setSource] = useState("mt5:XAUUSDm");
  const [mode, setMode] = useState<Mode>("current");
  const [selected, setSelected] = useState("");
  const [focus, setFocus] = useState<Illustration[]>([]);
  const [job, setJob] = useState<Job>();
  const client = useQueryClient();
  const [studyOpen, setStudyOpen] = useState(false);
  const study = useRead<Study>("/evaluation", enabled, 30000);
  const liveFeedback = !!study.data?.readerFeedback && !study.error && mode === "current" && !chart?.replay;
  const readOnly = !study.data || !!study.data.readOnly || !!study.error;
  const evaluation = !readOnly && studyOpen && !chart?.replay && study.data;
  const overlayAllowed = !!study.data?.controls?.overlay && !study.data.halted && !study.error;
  const scope = "?source=" + encodeURIComponent(source) + "&mode=" + mode;
  const latest = useRead<Latest>("/latest" + scope, enabled, 60000);
  const health = useRead<Health>(
    "/health?source=" + encodeURIComponent(source),
    enabled && !!study.data && mode === "current" && !chart?.replay,
    60000,
  );
  const history = useRead<Entry[]>("/briefings" + scope + "&limit=100", enabled);
  const entries = history.data?.filter((e) => availableAt(e, chart?.replay?.as_of)) ?? [];
  const choice = chart?.replay ? (entries.find((e) => e.id === selected)?.id ?? "") : selected;
  const rid = choice || (chart?.replay ? entries[0]?.id : undefined);
  const detail = useRead<Report>("/briefings/" + rid, enabled && !!rid, 60000);
  const report = rid ? detail.data : chart?.replay ? null : latest.data?.report;
  const start = useMutation({
    mutationFn: (body: object) => analyst<Job>("/runs", body),
    retry: false,
    onSuccess: (result) => setJob(result),
  });
  const poll = useRead<Job>("/runs/" + job?.id, !!job && active(job), 3000);
  useEffect(() => {
    if (job && poll.data && !active(poll.data) && active(job)) {
      setJob(poll.data);
      void client.invalidateQueries({ queryKey: ["analyst"] });
    }
  }, [job, poll.data, client]);
  useEffect(() => {
    setFocus([]);
  }, [report?.id, enabled]);
  const error = latest.error || history.error || (rid ? detail.error : null);
  const busy = start.isPending || active(job) || active(latest.data?.last_run);
  function reset() {
    setSelected("");
    setFocus([]);
    start.reset();
  }
  const overlay =
    enabled &&
    !evaluation &&
    overlayAllowed &&
    !error &&
    report &&
    focus.length &&
    focus[0].report.id === report.id &&
    !blocked(report, chart)
      ? focus
      : undefined;
  const panel = enabled ? (
    <section
      className="analyst"
      aria-label="AI Analyst"
      onKeyDown={(e) => {
        if (e.key === "Escape") setFocus([]);
        if (e.key !== "Escape") e.stopPropagation();
      }}
    >
      <header>
        <div className="ai-row">
          <strong className="ai-title">
            <Sparkles size={16} /> AI Analyst
          </strong>
          <button
            title="Tải lại"
            aria-label="Tải lại"
            onClick={() => void client.invalidateQueries({ queryKey: ["analyst"] })}
          >
            <RefreshCw size={14} />
          </button>
        </div>
        {study.data?.readOnly && (
          <small>LIVE · Phân tích tại LIVE{liveFeedback ? " · Có thể phản hồi" : ""}</small>
        )}
        {!readOnly && !chart?.replay && study.data && (
          <button
            aria-pressed={!!evaluation}
            onClick={() => {
              setFocus([]);
              setStudyOpen(!studyOpen);
            }}
          >
            {evaluation ? "← Quay lại báo cáo" : "Nghiệm thu DEV · " + study.data.paired + "/8"}
          </button>
        )}
        {study.error && <p>Không tải được trạng thái nghiệm thu.</p>}
        {study.data?.halted && <p>Đã dừng do lỗi nghiêm trọng.</p>}
        {!evaluation && (
          <>
            <div className="ai-row">
              <select
                aria-label="Nguồn dữ liệu"
                value={source}
                onChange={(e) => {
                  reset();
                  setSource(e.target.value);
                }}
              >
                <option value="mt5:XAUUSDm">XAUUSDm</option>
                {mode === "replay" && <option value="mt5:XAUUSDc">XAUUSDc · Lưu trữ Cent</option>}
              </select>
              <select
                aria-label="Chế độ"
                value={mode}
                onChange={(e) => {
                  reset();
                  if (e.target.value === "current") setSource("mt5:XAUUSDm");
                  setMode(e.target.value as Mode);
                }}
              >
                <option value="current">Hiện tại</option>
                <option value="replay">Replay</option>
              </select>
            </div>
            <div className="ai-row">
              <History size={15} />
              <select
                aria-label="Lịch sử báo cáo"
                value={choice}
                onChange={(e) => {
                  setFocus([]);
                  setSelected(e.target.value);
                }}
              >
                <option value="">Bản mới nhất</option>
                {entries.map((r) => (
                  <option key={r.id} value={r.id}>
                    {local(r.as_of)}
                  </option>
                ))}
              </select>
            </div>
            {!!study.data && mode === "current" && !chart?.replay && (
              <HealthPanel data={health.data} failed={!!health.error} />
            )}
            {!readOnly && mode === "current" && !chart?.replay && (
              <button
                className="ai-action"
                disabled={
                  busy ||
                  !!error ||
                  study.data?.halted ||
                  health.data?.manual_remaining === 0 ||
                  chart?.symbol !== "XAUUSD" ||
                  chart.layers.candles.at(-1)?.source !== source
                }
                title="Phân tích nến M15 mới nhất của nguồn đã chọn, dùng hạn mức Codex DEV"
                onClick={() => {
                  reset();
                  start.mutate({ source });
                }}
              >
                <Sparkles size={14} />
                {busy ? "Đang xử lý…" : "Analyze Now · M15 mới nhất"}
              </button>
            )}
            {mode === "current" && chart?.layers.candles.at(-1)?.source !== source && (
              <small>Chọn đúng nguồn chart để phân tích.</small>
            )}
            {source === "mt5:XAUUSDc" && (
              <small>Báo cáo Cent lưu trữ. Chart hiện dùng XAUUSDm, giá có thể khác.</small>
            )}
            {busy && <p role="status">Đang chờ worker DEV. Báo cáo cũ vẫn được giữ.</p>}
            {job?.status === "failed" && !start.isPending && <p role="alert">Phân tích lỗi · {job.error}</p>}
            {latest.data?.last_failure && (
              <small>
                Lỗi gần nhất · {local(latest.data.last_failure.as_of)} · {latest.data.last_failure.error}
              </small>
            )}
            {(start.error || poll.error || error) && (
              <p role="alert">
                Không kết nối được AI. {(start.error || poll.error || error)?.message}{" "}
                <button
                  onClick={() => {
                    start.reset();
                    void client.invalidateQueries({ queryKey: ["analyst"] });
                  }}
                >
                  Thử lại
                </button>
              </p>
            )}
          </>
        )}
      </header>
      {evaluation ? (
        <AnalystStudy
          data={evaluation}
          open={(id) => {
            setStudyOpen(false);
            setSource("mt5:XAUUSDm");
            setMode("current");
            setSelected(id);
          }}
        />
      ) : (
        <>
          {(latest.isLoading || detail.isLoading) && <p role="status">Đang tải báo cáo…</p>}
          {!report && !latest.isLoading && !detail.isLoading && !error && (
            <div className="ai-empty">
              <History size={24} />
              <strong>Chưa có báo cáo {mode === "current" ? "hiện tại" : "replay"}</strong>
              {mode === "current" && (
                <button
                  onClick={() => {
                    reset();
                    setMode("replay");
                  }}
                >
                  Xem báo cáo lịch sử →
                </button>
              )}
            </div>
          )}
          {report && (
            <Reader
              key={report.id}
              report={report}
              chart={chart}
              entries={entries}
              historical={mode === "replay" || (!!selected && selected !== latest.data?.report?.id)}
              liveFeedback={liveFeedback}
              readOnly={readOnly}
              canIllustrate={overlayAllowed}
              previousStudy={!!study.data?.observations?.find((o) => o.id === report.id)?.previous}
              canRate={!chart?.replay && !!study.data?.observations?.some((o) => o.id === report.id)}
              focus={overlay ?? []}
              setZones={(zones) => {
                if (!zones.length) return setFocus([]);
                if (!overlayAllowed || error || blocked(report, chart)) return;
                // Preserve scenario guides. Bulk selection is not an individual zone view.
                setFocus(
                  zones.map((zone) => overlay?.find((i) => i.zone.id === zone.id) ?? { report, zone }),
                );
              }}
              jump={jump}
              show={(zone, scenario) => {
                if (!overlayAllowed || blocked(report, chart)) return;
                const next = toggleZone(focus, { report, zone, scenario });
                setFocus(next);
                if (next.length < focus.length) return;
                if (!readOnly || liveFeedback)
                  void analyst((readOnly ? "/reader/" : "/briefings/") + report.id + "/views", {
                    zone_id: zone.id,
                  }).catch(() => undefined);
                if (scenario) closeMobile();
              }}
            />
          )}
        </>
      )}
    </section>
  ) : null;
  const overlayHistorical =
    overlay &&
    (mode === "replay" ||
      (!!selected && selected !== latest.data?.report?.id) ||
      overlay.some(
        ({ scenario }) =>
          scenario &&
          (Date.parse(scenario.expires_at_utc) <= Date.now() ||
            terminalState(report?.tracking.find((t) => t.id === scenario.id)?.state)),
      ));
  return { panel, overlay, overlayHistorical };
}

type ReaderProps = {
  liveFeedback: boolean;
  readOnly: boolean;
  canIllustrate: boolean;
  canRate: boolean;
  previousStudy: boolean;
  report: Report;
  chart?: ChartPayload;
  entries: Entry[];
  historical: boolean;
  focus: Illustration[];
  setZones: (zones: Area[]) => void;
  show: (z: Area, s?: Scenario) => void;

  jump: (at: string) => void;
};

function Reader({
  liveFeedback,
  readOnly,
  canIllustrate,
  previousStudy,
  canRate,
  report: r,
  chart,
  entries,
  historical,
  focus,
  setZones,
  show,

  jump,
}: ReaderProps) {
  const b = r.briefing;
  const [all, setAll] = useState(false);
  const [compare, setCompare] = useState("");
  const other = useRead<Report>("/briefings/" + compare, !!compare);
  const [order, setOrder] = useState<AreaOrder>("distance");
  const update = !historical && !chart?.replay ? r.update : null;
  const context = r.context;
  const quote = update?.price ?? context?.price;
  const areas = orderedAreas(r, order, quote);
  const shown =
    all || order === "price" ? areas : order === "distance" ? visibleAreas(areas, quote) : areas.slice(0, 3);
  const nearest = orderedAreas(r, "distance", quote)[0];
  const delta = update && context?.price != null ? update.price - context.price : null;
  const activeSession = session(r.as_of);
  const stop = canIllustrate ? blocked(r, chart) : "Minh họa đang tắt.";
  const old = historical || Date.now() - Date.parse(r.as_of) > 4 * 3600000;
  const selectedIds = new Set(focus.map((i) => i.zone.id));
  const before = !availableAt(r, chart?.replay?.as_of);
  const onReplay = !!chart?.replay;
  if (before) return <p role="alert">Báo cáo chưa có ở thời điểm replay.</p>;
  return (
    <>
      <article>
        {old && <div className="ai-warning">LỊCH SỬ · Không dùng như báo cáo hiện tại</div>}
        <div className="ai-row">
          <strong>{local(r.as_of)} VN</strong>
          <span className="ai-tag">{r.session_name || (r.mode === "replay" ? "Replay" : "Thủ công")}</span>
        </div>
        <small>Phiên đang mở lúc lập · {activeSession}</small>
        {update && (
          <section className="ai-pulse">
            <h3>M1 · {local(update.at)} VN</h3>
            <div className="ai-row">
              <strong>{price(update.price)}</strong>
              {delta != null && (
                <span>
                  {delta > 0 ? "+" : ""}
                  {price(delta)} từ {price(context!.price!)}
                </span>
              )}
            </div>
            {nearest && (
              <small>
                Gần nhất · {name(nearest)} ·{" "}
                {distanceTo(nearest, update.price) === 0
                  ? "Giá trong vùng"
                  : "cách " + price(distanceTo(nearest, update.price))}
              </small>
            )}
            {update.stale && <p className="ai-warning">Nến đã cũ · xem thời điểm M1</p>}
            {!update.complete && <small>Chuỗi M1 có khoảng nghỉ. Chưa thể xác nhận mọi lần chạm.</small>}
            {delta != null && !!context?.atr && Math.abs(delta) >= context.atr && (
              <small>Đã dịch chuyển ít nhất 1 ATR H1 so với báo cáo gốc.</small>
            )}
          </section>
        )}
        {!update && context?.price != null && (
          <small>
            Giá gốc {price(context.price)}
            {!historical && !chart?.replay ? " · Chưa có cập nhật M1" : ""}
          </small>
        )}

        <details>
          <summary>
            {r.source} ·{" "}
            {b.data_status === "ready" ? "Đủ dữ liệu" : "Giới hạn dữ liệu (" + b.missing.length + ")"}
          </summary>
          {b.missing.map((k) => (
            <small key={k}>{missingLabel(k)}</small>
          ))}
          {Object.entries(context?.gaps ?? {}).map(([tf, g]) => (
            <details key={tf}>
              <summary>
                {tf} · {g.length} khoảng chưa xác minh
              </summary>
              {g.map(([a, b]) => (
                <small key={a}>
                  {local(a)} – {local(b)} VN
                </small>
              ))}
            </details>
          ))}
          {Object.entries(context?.breaks ?? {}).map(([tf, g]) => (
            <small key={tf}>
              {tf} · {g.length} khoảng nghỉ theo lịch
            </small>
          ))}
          <small>Công bố {local(r.published)} VN</small>
        </details>
        <h4>Nhận định gốc · {local(r.as_of)} VN</h4>
        <p className="ai-summary">{b.summary}</p>
        {r.review && (
          <section className="ai-pulse">
            <h3>{r.review.events.length ? "Diễn biến từ bản trước" : "Cơ sở phân tích"} · Skill 2.0</h3>
            {r.review.partial && <small>Khoảng quan sát thiếu nến. Chỉ hiện các mốc đã ghi nhận.</small>}
            {r.review.events.map((e, i) => (
              <p key={i}>
                {local(e.at)} VN · {e.label}
              </p>
            ))}
            <details>
              <summary>Căn cứ nhận định</summary>
              {r.review.summary.map((ref) => (
                <small key={ref}>{evidenceTime(ref)}</small>
              ))}
            </details>
          </section>
        )}
        {(context?.bull || context?.bear) && (
          <details>
            <summary>Hai góc nhìn</summary>
            <p>
              <b>Tăng · </b>
              {context.bull}
            </p>
            <p>
              <b>Giảm · </b>
              {context.bear}
            </p>
          </details>
        )}
        {!!Object.keys(context?.profiles ?? {}).length && (
          <details>
            <summary>Volume Profile · tick volume lúc lập</summary>
            {Object.entries(context!.profiles).map(([key, v]) => (
              <div key={key}>
                <b>{key === "current_broker_day" ? "Phiên lập báo cáo" : "Phiên trước"}</b>
                <div className="ai-row">
                  <span>POC {price(v.poc)}</span>
                  <span>VAH {price(v.vah)}</span>
                  <span>VAL {price(v.val)}</span>
                </div>
              </div>
            ))}
          </details>
        )}
        <h4>Thay đổi chính</h4>
        <p>{b.change}</p>
        <details>
          <summary>Điều cần chờ &amp; phản biện</summary>
          <p>{b.wait_for}</p>
          <p>{b.reconsider_if}</p>
        </details>
        {stop && <p className="ai-warning">{stop}</p>}
        {!onReplay && chart?.symbol === b.symbol && (old || stop) && (
          <button onClick={() => jump(r.as_of)}>
            <Crosshair size={14} /> Mở chart M15 tại báo cáo
          </button>
        )}
      </article>
      <article>
        <h3>
          Vùng giá <span>{areas.length}</span>
        </h3>
        {!areas.length && <p>Chưa có vùng đủ điều kiện.</p>}
        <select
          aria-label="Sắp xếp vùng"
          value={order}
          onChange={(e) => {
            setOrder(e.target.value as AreaOrder);
            setAll(false);
          }}
        >
          <option value="distance">Gần giá · ưu tiên hai phía</option>
          <option value="priority">Độ quan trọng lúc lập</option>
          <option value="price">Giá cao đến thấp</option>
        </select>
        <div className="ai-zone-controls" role="group" aria-label="Minh họa vùng trên chart">
          <span aria-live="polite">Đang hiện {focus.length} vùng:</span>
          <div className="ai-zone-switch">
            <button type="button" disabled={!focus.length} onClick={() => setZones([])}>
              Ẩn tất cả
            </button>
            <button
              type="button"
              role="switch"
              aria-label="Hiện tất cả vùng"
              aria-checked={areas.length > 0 && focus.length === areas.length}
              disabled={!!stop || !areas.length}
              onClick={() => setZones(focus.length === areas.length ? [] : areas)}
            >
              <span />
            </button>
            <button
              type="button"
              disabled={!!stop || focus.length === areas.length}
              onClick={() => setZones(areas)}
            >
              Hiện tất cả
            </button>
          </div>
        </div>
        {r.review &&
          Object.entries(r.review.notes).map(([key, note]) => {
            const zone = areas.find((a) => a.display_id === key);
            if (!zone) return null;
            return (
              <details key={key} className="ai-pulse">
                <summary>
                  {key} · {bounds(zone)} · Vì sao ưu tiên?
                </summary>
                <p>{note.why}</p>
                {note.basis.map((ref) => (
                  <small key={ref}>{evidenceTime(ref)}</small>
                ))}
                {note.shared && <small>Các mốc chung nguồn chỉ tính một lần.</small>}
                <h4>Điểm bất lợi</h4>
                <p>{note.weakness}</p>
                <small>{evidenceTime(note.challenge)}</small>
              </details>
            );
          })}
        {areas
          .filter((z) => shown.includes(z) || selectedIds.has(z.id))
          .map((z) => (
            <div key={z.id} className="ai-zone">
              <button
                disabled={!!stop}
                data-side={zoneStyle(r, z).side}
                aria-pressed={selectedIds.has(z.id)}
                onClick={() => show(z)}
              >
                <b>
                  {name(z)} {zoneStyle(r, z).side}
                </b>
                <strong>{bounds(z)}</strong>
                {selectedIds.has(z.id) ? <Check size={16} /> : <Crosshair size={14} />}
              </button>
              <small>
                {category(z)} ·{" "}
                {context?.zones[z.id] === "support"
                  ? "Hỗ trợ"
                  : context?.zones[z.id] === "resistance"
                    ? "Kháng cự"
                    : "Vùng giá"}
                {quote != null &&
                  (distanceTo(z, quote) === 0
                    ? " · Giá trong vùng"
                    : " · Cách " + price(distanceTo(z, quote)))}
              </small>
              {update && <small>{zoneState[update.zones[z.id]]}</small>}
              <p>
                {z.evidence_ids
                  .map((id) => b.evidence[id]?.split(" · ")[0])
                  .filter(Boolean)
                  .join(" · ") || z.reason}
              </p>
              <Evidence report={r} zone={z} />
            </div>
          ))}
        {areas.length > 3 && order !== "price" && (
          <button onClick={() => setAll(!all)}>
            {all ? "Thu gọn" : "Xem thêm " + (areas.length - 3) + " vùng"}
          </button>
        )}
      </article>
      <article>
        <h3>
          Kịch bản <span>{b.scenarios.length}</span>
        </h3>
        {!!b.scenarios.length && (
          <small>
            Chỉ xét vô hiệu từ lúc chạm vùng. M1 trọn phút sau công bố dùng để xác định chạm, M15 và H1 xét
            khi đóng.
          </small>
        )}
        {!b.scenarios.length && <p>Chưa có kịch bản đủ điều kiện.</p>}
        {b.scenarios.map((s) => {
          const up = s.confirm.op === "close_above";
          const z = areas.find((a) => a.id === s.zone_id)!;
          const tracking = r.tracking.find((t) => t.id === s.id);
          const ended = terminalState(tracking?.state) || Date.parse(s.expires_at_utc) <= Date.now();
          return (
            <div key={s.id} className={"ai-zone" + (ended ? " ai-ended" : "")}>
              {!onReplay && tracking && <TrackingStatus tracking={tracking} ended={ended} />}
              <button
                disabled={!!stop}
                onClick={() => show(z, s)}
                aria-pressed={focus.some((i) => i.scenario?.id === s.id)}
              >
                {up ? (
                  <ArrowUpRight size={17} color="#5eead4" />
                ) : (
                  <ArrowDownRight size={17} color="#fda4af" />
                )}
                <strong>
                  {ended && !onReplay ? "Xem lại · " : ""}
                  {name(z)} · {up ? "Tăng" : "Giảm"} · v{s.scenario_version}
                </strong>
                <Crosshair size={14} />
              </button>
              <p>{s.thesis}</p>
              {s.display_id && r.review?.watch[s.display_id] && (
                <p>
                  <strong>Dấu hiệu phân biệt</strong> · {r.review.watch[s.display_id]}
                </p>
              )}
              <dl>
                <dt>M15 chạm</dt>
                <dd>{bounds(z)}</dd>
                {[s.confirm, s.invalidate].map((c, i) => (
                  <div key={c.ref}>
                    <dt>
                      {i ? "Vô hiệu" : "Xác nhận"} · {c.tf}
                    </dt>
                    <dd>
                      đóng {c.op === "close_above" ? "trên" : "dưới"} {price(b.levels[c.ref])}
                    </dd>
                  </div>
                ))}
                <dt>Mục tiêu</dt>
                <dd>{price(b.levels[s.objective_ids[0]])}</dd>
              </dl>
              <small>Hạn {local(s.expires_at_utc)} VN</small>
              <p>
                <b>Phản biện</b> · {s.counterargument}
              </p>
              {tracking && !onReplay && tracking.milestones?.confirmed && (
                <small>Từng xác nhận · {local(tracking.milestones.confirmed)} VN</small>
              )}
              {tracking && !onReplay && tracking.mfe != null && (
                <small title="Tính từ giá đóng xác nhận, chỉ dùng các nến sau đó">
                  Sau xác nhận · MFE {tracking.mfe} · MAE {tracking.mae} USD
                </small>
              )}
              {tracking && !onReplay && <Timeline id={s.id} state={tracking.state} gap={!!tracking.gap} />}
            </div>
          );
        })}
      </article>
      <article>
        <h3>Đối chiếu báo cáo</h3>
        <select aria-label="So sánh với" value={compare} onChange={(e) => setCompare(e.target.value)}>
          <option value="">Chọn mốc cùng nguồn</option>
          {entries
            .filter((e) => e.id !== r.id && availableAt(e, chart?.replay?.as_of))
            .map((e) => (
              <option key={e.id} value={e.id}>
                {local(e.as_of)} {r.previous_id === e.id ? "· liền trước" : ""}
              </option>
            ))}
        </select>
        {other.isLoading && <small>Đang đối chiếu…</small>}
        {other.error && <p role="alert">Không tải được bản đối chiếu.</p>}
        {other.data && availableAt(other.data, chart?.replay?.as_of) && (
          <div className="ai-compare">
            {[other.data, r].map((v) => (
              <div key={v.id}>
                <strong>{local(v.as_of)}</strong>
                <p>{v.briefing.summary}</p>
                {v.briefing.zones.map((z) => (
                  <small key={z.id}>
                    {name(z)} · {bounds(z)}
                  </small>
                ))}
                {v.briefing.scenarios.map((s) => (
                  <small key={s.id}>
                    {s.confirm.tf} {s.confirm.op === "close_above" ? "↑" : "↓"}{" "}
                    {price(v.briefing.levels[s.confirm.ref])} → {price(v.briefing.levels[s.objective_ids[0]])}
                  </small>
                ))}
              </div>
            ))}
          </div>
        )}
      </article>
      {(!readOnly || liveFeedback) && (
        <details>
          <summary>Đánh giá báo cáo</summary>
          <Feedback id={r.id} live={readOnly} />

          {canRate && previousStudy && <small>Phiếu bản cũ · lưu riêng, không cộng vào 20 bản mới.</small>}
          {canRate && (
            <details>
              <summary>Chấm chi tiết · tùy chọn</summary>
              <ScoreForm sample={r.id} live={readOnly} />
            </details>
          )}
        </details>
      )}
    </>
  );
}

function Evidence({ report, zone }: { report: Report; zone: Area }) {
  const scenarios = report.briefing.scenarios.filter((s) => s.zone_id === zone.id);
  return (
    <details>
      <summary>Nến nguồn &amp; phản biện</summary>
      {zone.evidence_ids.map((ref) => {
        const c = report.source_bars?.[ref];
        return (
          <div key={ref}>
            <p>{report.briefing.evidence[ref]}</p>
            {c && (
              <small>
                {c.tf} · {local(c.open_time)} VN {c.origin === "archive" ? "· kho nến" : ""}
                <br />O {price(c.open)} · H {price(c.high)}
                <br />L {price(c.low)} · C {price(c.close)}
              </small>
            )}
          </div>
        );
      })}
      <p>
        <b>Phản biện</b> ·{" "}
        {scenarios.map((s) => s.counterargument).join(" ") || report.briefing.reconsider_if}
      </p>
    </details>
  );
}

function Timeline({ id, state, gap }: { id: string; state: string; gap: boolean }) {
  const [open, setOpen] = useState(false);
  const events = useRead<{ events: { at: string; kind: string }[] }>(
    "/scenarios/" + id + "/events",
    open,
    60000,
  );
  return (
    <details onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>
        {states[state] || state} · Nhật ký {gap && state !== "pending_data" ? "· Thiếu nến" : ""}
      </summary>
      {events.isLoading && <small>Đang tải…</small>}
      {events.error && <small>Không tải được nhật ký.</small>}
      {events.data?.events.map((e) => (
        <small key={e.at + e.kind}>
          {local(e.at)} · {states[e.kind] || "Thiếu nến"}
        </small>
      ))}
    </details>
  );
}

function Feedback({ id, live }: { id: string; live: boolean }) {
  const [rating, setRating] = useState("useful");
  const [note, setNote] = useState("");
  const send = useMutation({
    mutationFn: () => analyst(live ? "/reader/feedback" : "/feedback", { briefing_id: id, rating, note }),
    retry: false,
  });
  return (
    <article>
      <h3>Phản hồi nhanh</h3>
      {send.isSuccess ? (
        <p role="status">Đã lưu phản hồi.</p>
      ) : (
        <>
          <select aria-label="Đánh giá" value={rating} onChange={(e) => setRating(e.target.value)}>
            <option value="useful">Hữu ích</option>
            <option value="missing_zone">Thiếu vùng</option>
            <option value="too_many_zones">Quá nhiều vùng</option>
            <option value="wrong_context">Sai bối cảnh</option>
          </select>
          <textarea
            maxLength={1000}
            aria-label="Ghi chú"
            placeholder="Ghi chú tùy chọn"
            value={note}
            onChange={(e) => setNote(e.target.value)}
          />
          {send.error && <p role="alert">Chưa gửi được phản hồi.</p>}
          <button disabled={send.isPending} onClick={() => send.mutate()}>
            Gửi phản hồi
          </button>
        </>
      )}
    </article>
  );
}

type Health = {
  environment?: string;
  late?: boolean;
  market_open?: boolean;
  backup?: { checked: string | null; stale: boolean };
  checked: string | null;
  scheduled: boolean;
  scheduler_error: string | null;
  next: { at: string; session: string } | null;
  slot: { slot: string; due: string; state: string; reason: string | null } | null;
  remaining: number;
  manual_remaining: number;
  last_success: { as_of: string; finished: string } | null;
  age_seconds: number | null;
  latency_seconds: number | null;
  error: string | null;
  python_map: {
    as_of: string;
    zones: { role: string; low: number; high: number; reason: string }[];
  } | null;
};

export function HealthPanel({ data, failed }: { data?: Health; failed: boolean }) {
  if (failed) return <small>Không đọc được trạng thái lịch AI.</small>;
  if (!data) return <small>Đang kiểm tra lịch AI…</small>;
  const stale = !data.checked || Date.now() - Date.parse(data.checked) > 11 * 60000;
  const sessions: Record<string, string> = { asia: "Á", london: "London", new_york: "New York" };
  const age = Math.floor((data.age_seconds ?? 0) / 60);
  const last = data.last_success;
  return (
    <div className="ai-health">
      {data.scheduled ? (
        <>
          {data.late && <p className="ai-warning">Phiên gần nhất trễ hơn 10 phút.</p>}
          {data.market_open === false && <small>Ngoài giờ giao dịch theo lịch.</small>}
          {data.backup?.stale && <p className="ai-warning">Chưa xác minh backup trong 36 giờ.</p>}
          {stale && <p className="ai-warning">Chưa nhận được kiểm tra lịch trong 11 phút qua.</p>}
          {data.slot && ["failed", "missed"].includes(data.slot.state) && (
            <p className="ai-warning">Chưa phát hành báo cáo phiên gần nhất · {data.slot.reason}</p>
          )}
          {data.scheduler_error && <p className="ai-warning">Lỗi lịch · {data.scheduler_error}</p>}
          {data.slot && ["running", "retry", "waiting"].includes(data.slot.state) && (
            <p role="status">Phiên mới chưa phát hành · đang chờ dữ liệu hoặc phân tích.</p>
          )}
          {data.next && (
            <p>
              Phiên tới · {sessions[data.next.session]}
              <br />
              <strong>{local(data.next.at)} VN</strong>
            </p>
          )}
        </>
      ) : (
        <p>
          {data.environment === "LIVE"
            ? "Lịch tự động đang tắt cho nguồn này."
            : "Nguồn này chỉ chạy thủ công."}
        </p>
      )}
      <details>
        <summary>
          Còn {data.remaining}/6 lượt cục bộ
          {!data.scheduled && data.environment !== "LIVE" && ` · thủ công ${data.manual_remaining}`}
        </summary>
        <small>Hạn mức tài khoản Codex có thể khác bộ đếm cục bộ.</small>
        {data.backup?.checked && <small>Đã thử phục hồi lúc {local(data.backup.checked)} VN</small>}
        {data.scheduled && data.checked && <small>Kiểm tra lúc {local(data.checked)} VN</small>}
        {data.slot && (
          <small>
            {local(data.slot.due)} · {data.slot.state} {data.slot.reason}
          </small>
        )}
        {last && (
          <small>
            Thành công {local(last.finished)} VN · trễ {Math.round(data.latency_seconds ?? 0)} giây so với nến
          </small>
        )}
      </details>
      {last && (
        <small>
          Báo cáo AI · {local(last.as_of)} VN · {Math.floor(age / 60)} giờ {age % 60} phút trước
        </small>
      )}
      {data.error && <p className="ai-warning">Chưa có AI mới · {data.error}</p>}
      {data.python_map && (
        <div className="ai-fallback">
          <strong>Chỉ Python · {local(data.python_map.as_of)} VN</strong>
          <small>Vùng tính từ nến, chưa có diễn giải AI.</small>
          {!data.python_map.zones.length && <small>Chưa có vùng đủ điều kiện.</small>}
          {data.python_map.zones.map((z, i) => (
            <details key={i}>
              <summary>
                {z.role === "support" ? "Hỗ trợ" : "Kháng cự"} · {price(z.low)} – {price(z.high)}
              </summary>
              <small>{z.reason}</small>
            </details>
          ))}
        </div>
      )}
    </div>
  );
}
