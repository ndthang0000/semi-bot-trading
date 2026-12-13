import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowDownRight, ArrowUpRight, Crosshair, EyeOff, History, RefreshCw, Sparkles } from "lucide-react";
import { useEffect, useState } from "react";
import { analyst, availableAt, blocked, session, sortedAreas } from "../api/analyst";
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
const price = (n: number) => n.toFixed(3);
const bounds = (z: Area) => price(z.low) + " – " + price(z.high);
const name = (z: Area) => z.display_id || z.id;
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
  const [focus, setFocus] = useState<Illustration>();
  const [job, setJob] = useState<Job>();
  const client = useQueryClient();
  const [studyOpen, setStudyOpen] = useState(false);
  const study = useRead<Study>("/evaluation", enabled, 30000);
  const readOnly = !study.data || !!study.data.readOnly || !!study.error;
  const evaluation = !readOnly && studyOpen && !chart?.replay && study.data;
  const overlayAllowed = !!study.data?.controls?.overlay && !study.data.halted && !study.error;
  const scope = "?source=" + encodeURIComponent(source) + "&mode=" + mode;
  const latest = useRead<Latest>("/latest" + scope, enabled, 60000);
  const health = useRead<Health>(
    "/health?source=" + encodeURIComponent(source),
    enabled && !readOnly && mode === "current" && !chart?.replay,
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
    setFocus(undefined);
  }, [report?.id, enabled]);
  const error = latest.error || history.error || (rid ? detail.error : null);
  const busy = start.isPending || active(job) || active(latest.data?.last_run);
  function reset() {
    setSelected("");
    setFocus(undefined);
    start.reset();
  }
  const overlay =
    enabled &&
    !evaluation &&
    overlayAllowed &&
    !error &&
    focus &&
    focus.report.id === report?.id &&
    !blocked(focus.report, chart)
      ? focus
      : undefined;
  const panel = enabled ? (
    <section
      className="analyst"
      aria-label="AI Analyst"
      onKeyDown={(e) => {
        if (e.key === "Escape") setFocus(undefined);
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
        {study.data?.readOnly && <small>LIVE · Chỉ đọc báo cáo từ DEV</small>}
        {!readOnly && !chart?.replay && study.data && (
          <button
            aria-pressed={!!evaluation}
            onClick={() => {
              setFocus(undefined);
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
                <option value="mt5:XAUUSDc">XAUUSDc</option>
              </select>
              <select
                aria-label="Chế độ"
                value={mode}
                onChange={(e) => {
                  reset();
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
                  setFocus(undefined);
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
            {!readOnly && mode === "current" && !chart?.replay && (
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
              readOnly={readOnly}
              canIllustrate={overlayAllowed}
              canRate={!chart?.replay && !!study.data?.observations?.some((o) => o.id === report.id)}
              focus={focus}
              hide={() => setFocus(undefined)}
              jump={jump}
              show={(zone, scenario) => {
                if (!overlayAllowed) return;
                if (!readOnly) void analyst("/briefings/" + report.id + "/views", { zone_id: zone.id }).catch(
                  () => undefined,
                );
                setFocus({ report, zone, scenario });
                closeMobile();
              }}
            />
          )}
        </>
      )}
    </section>
  ) : null;
  return { panel, overlay, hide: () => setFocus(undefined) };
}

type ReaderProps = {
  readOnly: boolean;
  canIllustrate: boolean;
  canRate: boolean;
  report: Report;
  chart?: ChartPayload;
  entries: Entry[];
  historical: boolean;
  focus?: Illustration;
  show: (z: Area, s?: Scenario) => void;
  hide: () => void;
  jump: (at: string) => void;
};

function Reader({
  readOnly,
  canIllustrate,
  canRate,
  report: r,
  chart,
  entries,
  historical,
  focus,
  show,
  hide,
  jump,
}: ReaderProps) {
  const b = r.briefing;
  const [all, setAll] = useState(false);
  const [compare, setCompare] = useState("");
  const other = useRead<Report>("/briefings/" + compare, !!compare);
  const areas = sortedAreas(r);
  const stop = canIllustrate ? blocked(r, chart) : "Minh họa đang tắt.";
  const old = historical || Date.now() - Date.parse(r.as_of) > 4 * 3600000;
  const current = focus?.report.id === r.id ? focus : undefined;
  const before = !availableAt(r, chart?.replay?.as_of);
  const onReplay = !!chart?.replay;
  if (before) return <p role="alert">Báo cáo chưa có ở thời điểm replay.</p>;
  return (
    <>
      <article>
        {old && <div className="ai-warning">LỊCH SỬ · Không dùng như báo cáo hiện tại</div>}
        <div className="ai-row">
          <strong>{local(r.as_of)} VN</strong>
          <span className="ai-tag">{session(r.as_of)}</span>
        </div>
        <details>
          <summary>
            {r.source} ·{" "}
            {b.data_status === "ready" ? "Đủ dữ liệu" : "Thiếu dữ liệu (" + b.missing.length + ")"}
          </summary>
          <p>{b.missing.join(" · ")}</p>
          <small>Công bố {local(r.published)} VN</small>
        </details>
        <p className="ai-summary">{b.summary}</p>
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
        {current && (
          <button onClick={hide}>
            <EyeOff size={14} /> Ẩn minh họa
          </button>
        )}
      </article>
      <article>
        <h3>
          Vùng giá <span>{areas.length}</span>
        </h3>
        {!areas.length && <p>Chưa có vùng đủ điều kiện.</p>}
        {areas.slice(0, all ? undefined : 3).map((z) => (
          <div key={z.id} className="ai-zone">
            <button
              disabled={!!stop}
              aria-pressed={current?.zone.id === z.id && !current.scenario}
              onClick={() => show(z)}
            >
              <b>{name(z)}</b>
              <strong>{bounds(z)}</strong>
              <Crosshair size={14} />
            </button>
            <p>{z.reason.split(" · ")[0]}</p>
            <Evidence report={r} zone={z} selected={current?.zone.id === z.id} />
          </div>
        ))}
        {areas.length > 3 && (
          <button onClick={() => setAll(!all)}>
            {all ? "Thu gọn" : "Xem thêm " + (areas.length - 3) + " vùng"}
          </button>
        )}
      </article>
      <article>
        <h3>
          Kịch bản <span>{b.scenarios.length}</span>
        </h3>
        {!b.scenarios.length && <p>Chưa có kịch bản đủ điều kiện.</p>}
        {b.scenarios.map((s) => {
          const up = s.confirm.op === "close_above";
          const z = areas.find((a) => a.id === s.zone_id)!;
          const tracking = r.tracking.find((t) => t.id === s.id);
          return (
            <div key={s.id} className="ai-zone">
              <button
                disabled={!!stop}
                onClick={() => show(z, s)}
                aria-pressed={current?.scenario?.id === s.id}
              >
                {up ? (
                  <ArrowUpRight size={17} color="#5eead4" />
                ) : (
                  <ArrowDownRight size={17} color="#fda4af" />
                )}
                <strong>
                  {name(z)} · {up ? "Tăng" : "Giảm"} · v{s.scenario_version}
                </strong>
                <Crosshair size={14} />
              </button>
              <p>{s.thesis}</p>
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
      {canRate && <ScoreForm sample={r.id} />}
      {!readOnly && <Feedback id={r.id} />}
    </>
  );
}

function Evidence({ report, zone, selected }: { report: Report; zone: Area; selected: boolean }) {
  const [open, setOpen] = useState(false);
  useEffect(() => {
    setOpen(selected);
  }, [selected]);
  const scenarios = report.briefing.scenarios.filter((s) => s.zone_id === zone.id);
  return (
    <details open={open} onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>Nến nguồn &amp; phản biện</summary>
      {zone.evidence_ids.map((ref) => {
        const c = report.source_bars?.[ref];
        return (
          <div key={ref}>
            <p>{report.briefing.evidence[ref]}</p>
            {c && (
              <small>
                {c.tf} · {local(c.open_time)} VN {c.origin === "archive" ? "· kho DEV" : ""}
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

function Feedback({ id }: { id: string }) {
  const [rating, setRating] = useState("useful");
  const [note, setNote] = useState("");
  const send = useMutation({
    mutationFn: () => analyst("/feedback", { briefing_id: id, rating, note }),
    retry: false,
  });
  return (
    <article>
      <h3>Đánh giá báo cáo</h3>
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
  if (failed) return <small>Không đọc được trạng thái lịch DEV.</small>;
  if (!data) return <small>Đang kiểm tra lịch DEV…</small>;
  const stale = !data.checked || Date.now() - Date.parse(data.checked) > 11 * 60000;
  const sessions: Record<string, string> = { asia: "Á", london: "London", new_york: "New York" };
  const age = Math.floor((data.age_seconds ?? 0) / 60);
  const last = data.last_success;
  return (
    <div className="ai-health">
      {data.scheduled ? (
        <>
          {stale && <p className="ai-warning">Chưa nhận được kiểm tra lịch trong 11 phút qua.</p>}
          {data.scheduler_error && <p className="ai-warning">Lỗi lịch · {data.scheduler_error}</p>}
          {data.next && (
            <p>
              Phiên tới · {sessions[data.next.session]}
              <br />
              <strong>{local(data.next.at)} VN</strong>
            </p>
          )}
        </>
      ) : (
        <p>Nguồn này chỉ chạy thủ công.</p>
      )}
      <details>
        <summary>
          Còn {data.remaining}/6 lượt DEV · thủ công {data.manual_remaining}
        </summary>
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
