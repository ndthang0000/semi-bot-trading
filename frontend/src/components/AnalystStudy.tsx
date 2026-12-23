import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { analyst } from "../api/analyst";

export type Study = {
  readOnly?: boolean;
  readerFeedback?: boolean;
  milestones?: Record<string, number>;
  version: string | null;
  changed: boolean;
  halted: boolean;
  controls: { module: boolean; overlay: boolean; schedule: boolean; multi_agent: boolean };
  days: number;
  valid: number;
  due: number;
  ontime: number;
  rated: number;
  cases: number;
  ready: number;
  paired: number;
  successful: number;
  failed: number;
  choice: string | null;
  means: Record<string, number>;
  score: number | null;
  median_seconds: number | null;
  observations: { id: string; as_of: string; previous?: boolean }[];
  blockers: string[];
  checks: { direction_changed: boolean }[];
};
type Candle = [string, number, number, number, number];
type Sample = {
  sample: string;
  position: number;
  price: number;
  source: string;
  missing: string[];
  chart: { cutoff: string; H1: Candle[]; M15: Candle[] };
  card: {
    summary: string;
    wait: string;
    reconsider: string;
    zones: { name: string; low: number; high: number; role: string; reasons: string[] }[];
    scenarios: {
      zone: string;
      direction: string;
      thesis: string;
      counter: string;
      reason: string;
      contrary: string;
      condition: string;
      invalid: string;
      target: number;
    }[];
  };
};
const labels = ["Đúng bối cảnh", "Chọn vùng giá", "Điều kiện rõ ràng", "Phản biện", "Dễ đọc"];
const stamp = (t: string) => new Date(t).toLocaleString("vi-VN", { timeZone: "Asia/Ho_Chi_Minh" });

function MiniChart({ bars, tf }: { bars: Candle[]; tf: string }) {
  const low = Math.min(...bars.map((b) => b[3])),
    high = Math.max(...bars.map((b) => b[2]));
  const y = (p: number) => 6 + ((high - p) * 78) / Math.max(high - low, 0.001);
  return (
    <figure>
      <figcaption>
        {tf} · {low} – {high}
      </figcaption>
      <svg viewBox="0 0 288 90" role="img" aria-label={tf + " · 48 nến trước mốc đánh giá"}>
        {bars.map(([t, o, h, l, c], i) => (
          <g key={t} transform={"translate(" + (3 + i * 6) + ",0)"} fill={c >= o ? "#5eead4" : "#fb7185"}>
            <title>
              {stamp(t)} VN · O {o} H {h} L {l} C {c}
            </title>
            <rect x={-0.5} y={y(h)} width={1} height={Math.max(1, y(l) - y(h))} />
            <rect x={-2} y={y(Math.max(o, c))} width={4} height={Math.max(1, Math.abs(y(o) - y(c)))} />
          </g>
        ))}
      </svg>
    </figure>
  );
}

export function ScoreForm({
  sample,
  position,
  started,
  onSaved,
  live = false,
}: {
  sample: string;
  position?: number;
  started?: number;
  onSaved?: () => void;
  live?: boolean;
}) {
  const [points, setPoints] = useState([0, 0, 0, 0, 0]);
  const [comment, setComment] = useState("");
  const [seconds, setSeconds] = useState("");
  const [critical, setCritical] = useState(false);
  const client = useQueryClient();
  const send = useMutation({
    mutationFn: () =>
      analyst(live ? "/reader/score" : "/evaluation/score", {
        sample,
        position,
        points,
        seconds: Number(seconds),
        comment,
        critical,
      }),
    retry: false,
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: ["analyst", "/evaluation"] });
      await client.invalidateQueries({ queryKey: ["analyst", "/evaluation/blind"] });
      onSaved?.();
    },
  });
  if (send.isSuccess) return <p role="status">Đã ghi nhận đánh giá.</p>;
  const valid =
    points.every((p) => p > 0) &&
    Number.isInteger(Number(seconds)) &&
    Number(seconds) > 0 &&
    Number(seconds) <= 86400 &&
    (!critical || comment.trim());
  return (
    <article className="ai-study">
      {started && (
        <button onClick={() => setSeconds(String(Math.max(1, Math.round((Date.now() - started) / 1000))))}>
          Đã tìm xong · ghi thời gian
        </button>
      )}
      <h3>Phiếu đánh giá</h3>
      <small>1 · Rất kém đến 5 · Rất tốt. Nếu không có kịch bản, hãy chấm cách giải thích lý do chờ.</small>
      {labels.map((label, i) => (
        <fieldset key={label}>
          <legend>{label}</legend>
          <div className="ai-row">
            {[1, 2, 3, 4, 5].map((n) => (
              <button
                key={n}
                aria-label={label + " " + n}
                aria-pressed={points[i] === n}
                onClick={() => setPoints(points.map((x, k) => (i === k ? n : x)))}
              >
                {n}
              </button>
            ))}
          </div>
        </fieldset>
      ))}
      <label>
        Giây để tìm vùng, phản biện và mức vô hiệu
        <input
          id="blind-seconds"
          type="number"
          min="1"
          max="86400"
          value={seconds}
          onChange={(e) => setSeconds(e.target.value)}
        />
      </label>
      <textarea
        aria-label="Nhận xét"
        value={comment}
        placeholder="Nhận xét"
        maxLength={1000}
        onChange={(e) => setComment(e.target.value)}
      />
      {!live && (
        <label>
          <input type="checkbox" checked={critical} onChange={(e) => setCritical(e.target.checked)} /> Sai
          nguồn giá, lộ dữ liệu tương lai hoặc ảnh hưởng Line
        </label>
      )}
      {critical && (
        <p className="ai-warning">
          Cần mô tả lỗi. Gửi phiếu này sẽ dừng công bố, lịch phân tích và lớp AI trên DEV.
        </p>
      )}
      <small>Phiếu chỉ gửi một lần cho mỗi bản.</small>
      {send.error && <p role="alert">Không ghi được. Tải lại để kiểm tra phiếu.</p>}
      <button className="ai-action" disabled={!valid || send.isPending} onClick={() => send.mutate()}>
        Lưu điểm
      </button>
    </article>
  );
}

function SampleView({ item }: { item: Sample }) {
  const [started, setStarted] = useState(0);
  if (!started)
    return (
      <button className="ai-action" onClick={() => setStarted(Date.now())}>
        Mở {item.sample} · mẫu {item.position}/3 và bấm giờ
      </button>
    );
  const c = item.card;
  return (
    <>
      <article className="ai-study">
        <h3>
          {item.sample} · Mẫu {item.position}/3
        </h3>
        <strong>
          {stamp(item.chart.cutoff)} VN · {item.price}
        </strong>
        <small>
          {item.source} · Thiếu {item.missing.join(", ") || "không"}
        </small>
        <MiniChart tf="H1" bars={item.chart.H1} />
        <MiniChart tf="M15" bars={item.chart.M15} />
        <p>{c.summary}</p>
        {c.zones.map((z) => (
          <div key={z.name}>
            <strong>
              {z.name} · {z.low} – {z.high}
            </strong>
            {z.reasons.map((r, i) => (
              <small key={i}>{r}</small>
            ))}
          </div>
        ))}
        {c.scenarios.map((s, i) => (
          <div key={i} className="ai-zone">
            <strong>
              {s.zone} · {s.direction === "up" ? "Tăng" : "Giảm"}
            </strong>
            <p>{s.thesis}</p>
            <small>{s.reason}</small>
            <p>Phản biện · {s.counter}</p>
            <small>{s.contrary}</small>
            <p>{s.condition}</p>
            <p>Vô hiệu · {s.invalid}</p>
            <p>Mốc đối chiếu · {s.target}</p>
          </div>
        ))}
        <p>{c.wait}</p>
        <p>{c.reconsider}</p>
      </article>
      <ScoreForm sample={item.sample} position={item.position} started={started} />
    </>
  );
}

export function AnalystStudy({ data, open }: { data: Study; open: (id: string) => void }) {
  const blind = useQuery({
    queryKey: ["analyst", "/evaluation/blind"],
    queryFn: ({ signal }) => analyst<Sample | null>("/evaluation/blind", undefined, signal),
    retry: 1,
    refetchInterval: 60000,
  });
  return (
    <>
      <article className="ai-study">
        <h3>
          Nghiệm thu DEV <span>Phase 8</span>
        </h3>
        <small>Phiên bản {data.version || "chưa đóng băng"} · LIVE tắt</small>
        {data.halted && <p role="alert">Đã dừng vì lỗi toàn vẹn.</p>}
        <strong>So sánh mù · {data.paired}/8 bộ đã chấm</strong>
        <progress max={8} value={data.paired} />
        <small>
          {data.ready} bộ sẵn sàng · {data.successful}/50 lượt thành công · {data.failed} lỗi
        </small>
        {data.milestones && (
          <small>
            Đã chạm {data.milestones.testing} · Từng xác nhận {data.milestones.confirmed}
          </small>
        )}
        <strong>Quan sát · {data.days}/10 ngày có báo cáo</strong>
        <progress max={20} value={data.rated} />
        <small>
          {data.rated}/20 bản đã chấm · {data.valid} bản hợp lệ · {data.ontime}/{data.due} đúng lịch
        </small>
        <small>
          Ổn định · {data.checks.length}/5 mốc · {data.checks.filter((c) => c.direction_changed).length} thay
          đổi hướng
        </small>
        {data.score != null && (
          <p>
            Hữu ích {data.score.toFixed(2)}/5 · Trung vị {data.median_seconds ?? "—"} giây
          </p>
        )}
        {data.choice && (
          <p>
            Đề xuất {data.choice} ·{" "}
            {Object.entries(data.means)
              .map(([k, v]) => k + " " + v.toFixed(2))
              .join(" · ")}
          </p>
        )}
        <details>
          <summary>Điều kiện chưa đạt ({data.blockers.length})</summary>
          {data.blockers.map((b) => (
            <small key={b}>{b}</small>
          ))}
        </details>
        {data.observations.length > 0 && (
          <details>
            <summary>Báo cáo theo phiên cần chấm</summary>
            {data.observations.map((o) => (
              <button key={o.id} onClick={() => open(o.id)}>
                {stamp(o.as_of)} VN {o.previous ? "· bản cũ" : ""}
              </button>
            ))}
          </details>
        )}
        {blind.isError && <p role="alert">Không tải được bộ so sánh.</p>}
        {blind.isSuccess && !blind.data && (
          <p>
            {data.paired === 8
              ? "Hoàn tất so sánh mù."
              : "Chưa có thêm bộ đủ ba mẫu. Hệ thống sẽ tự cập nhật."}
          </p>
        )}
      </article>
      {blind.data && <SampleView key={blind.data.sample + blind.data.position} item={blind.data} />}
    </>
  );
}
