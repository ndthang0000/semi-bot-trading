import { renderToStaticMarkup } from "react-dom/server";
import { expect, test } from "vitest";
import { HealthPanel, TrackingStatus } from "./AnalystPanel";

const sample = {
  scheduled: true,
  checked: null,
  scheduler_error: null,
  next: { session: "london", at: "2026-12-14T07:30:00Z" },
  slot: null,
  remaining: 0,
  manual_remaining: 0,
  last_success: null,
  age_seconds: null,
  latency_seconds: null,
  error: null,
  python_map: null,
};

test("shows a missing heartbeat and local session time", () => {
  const text = renderToStaticMarkup(<HealthPanel data={sample} failed={false} />);
  expect(text).toContain("11 phút");
  expect(text).toContain("London");
  expect(text).toContain("14:30");
  expect(text).toContain("0/6");
});

test("keeps historical AI time separate from the Python map", () => {
  const data = {
    ...sample,
    last_success: { as_of: "2026-12-14T00:00:00Z", finished: "2026-12-14T00:05:00Z" },
    age_seconds: 27000,
    latency_seconds: 300,
    error: "quota",
    python_map: {
      as_of: "2026-12-14T07:30:00Z",
      zones: [{ low: 3456, high: 3458, role: "support", reason: "Fibo" }],
    },
  };
  const text = renderToStaticMarkup(<HealthPanel data={data} failed={false} />);
  expect(text).toContain("Chỉ Python");
  expect(text).toContain("7 giờ 30 phút");
  expect(text).toContain("3456.000");
  expect(text).toContain("quota");
  expect(text).not.toContain("<button");
});

test("does not offer scheduled reports for other feeds", () => {
  const text = renderToStaticMarkup(<HealthPanel data={{ ...sample, scheduled: false }} failed={false} />);
  expect(text).toContain("chỉ chạy thủ công");
  expect(text).not.toContain("London");
});

test("distinguishes active, overdue and final scenario states", () => {
  const tracking = { id: "s", state: "waiting", checkpoint: "2026-12-15T07:30:00Z", gap: 0 };
  const current = renderToStaticMarkup(<TrackingStatus tracking={tracking} ended={false} />);
  expect(current).toContain("14:30");
  expect(current).toContain("Đang chờ");
  const overdue = renderToStaticMarkup(<TrackingStatus tracking={tracking} ended />);
  expect(overdue).toContain("Đã qua hạn");
  expect(overdue).not.toContain("Đang chờ");
  const done = renderToStaticMarkup(<TrackingStatus tracking={{ ...tracking, state: "completed" }} ended />);
  expect(done).toContain("Đạt mốc");
  expect(done).not.toContain("chờ đối chiếu");
});

test.each(["waiting", "retry", "running", "missed", "failed"])("warns on unpublished %s slot", (state) => {
  const slot = { slot: "live", due: "2026-12-15T07:30:00Z", state, reason: null };
  const text = renderToStaticMarkup(<HealthPanel data={{ ...sample, slot }} failed={false} />);
  expect(text).toMatch(/chưa phát hành/i);
});
