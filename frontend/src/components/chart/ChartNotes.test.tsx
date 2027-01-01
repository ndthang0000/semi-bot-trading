// @vitest-environment jsdom
import { act, type ComponentProps } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ChartNotes, noteStyle } from "./ChartNotes";
import { useChartStore } from "../../store/chartStore";
import type { ChartDrawing } from "../../types";

const anchor = { time: "2026-11-20T00:00:00Z", price: 3514.13 };
const point = { ...anchor, x: 299, y: 390 };
const note: ChartDrawing = {
  id: "note1",
  drawing_type: "note",
  symbol: "XAUUSD",
  anchors: [anchor],
  origin_timeframe: "M15",
  visible_timeframes: ["M15"],
  created_by: "test",
  content: "Ghi chú cũ",
  revision: 1,
  properties: { legacy: 1 },
  hidden: false,
  locked: false,
  created_at: anchor.time,
  updated_at: anchor.time,
};
type Props = ComponentProps<typeof ChartNotes>;
let host: HTMLDivElement, root: Root, props: Props;
const render = (changes: Partial<Props> = {}) =>
  act(() => {
    props = { ...props, ...changes };
    root.render(<ChartNotes {...props} />);
  });
const get = (s: string) => host.querySelector<HTMLElement>(s)!;
const press = async (key: string, ctrlKey = false) =>
  act(async () => {
    get("textarea").dispatchEvent(
      new KeyboardEvent("keydown", { key, ctrlKey, bubbles: true }),
    );
  });
const click = async (title: string) =>
  act(async () => {
    get('[title="' + title + '"]').click();
  });
function type(text: string) {
  const el = get("textarea");
  act(() => {
    Object.getOwnPropertyDescriptor(
      HTMLTextAreaElement.prototype,
      "value",
    )!.set!.call(el, text);
    el.dispatchEvent(new Event("input", { bubbles: true }));
  });
}
function pointer(target: Element, type: string, x = 100, y = 100) {
  target.dispatchEvent(
    Object.assign(
      new MouseEvent(type, { clientX: x, clientY: y, bubbles: true }),
      { pointerId: 1, isPrimary: true },
    ),
  );
}
beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
  localStorage.clear();
  useChartStore.getState().setShowNotes(true);
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
  props = {
    drawings: [{ drawing: note, points: [point] }],
    pending: null,
    selected: note.id,
    width: 310,
    height: 400,
    readOnly: false,
    select: vi.fn(),
    cancel: vi.fn(),
    create: vi.fn().mockResolvedValue(note),
    update: vi.fn().mockImplementation(async (d, p) => ({
      ...d,
      ...p,
      revision: d.revision + 1,
    })),
    remove: vi.fn(),
    point: vi.fn().mockReturnValue(point),
  };
});
afterEach(() => {
  act(() => root.unmount());
  host.remove();
  vi.unstubAllGlobals();
});
describe("ChartNotes", () => {
  it("bounds legacy styles and keeps the toolbar on screen", () => {
    expect(noteStyle({ width: 4000, color: "bad", size: 99 })).toMatchObject({
      width: 640,
      size: 14,
      color: "#f8fafc",
    });
    render();
    expect(host.textContent).toContain(note.content);
    expect(parseFloat(get(".chart-note").style.left)).toBeLessThan(50);
    expect(parseFloat(get(".cn-tools").style.top)).toBeLessThan(0);
  });
  it("preserves a Vietnamese draft across a chart refresh and saves on Ctrl+Enter", async () => {
    render({ pending: { anchor, ...point }, drawings: [], selected: null });
    type("Đáy H1\nChờ xác nhận");
    await click("Đậm");
    render({ height: 350 });
    await press("Enter");
    expect(props.create).not.toHaveBeenCalled();
    await press("Enter", true);
    expect(props.create).toHaveBeenCalledWith(
      anchor,
      expect.objectContaining({
        noteStyle: expect.objectContaining({ bold: true }),
      }),
      "Đáy H1\nChờ xác nhận",
    );
  });
  it("cancels edits on Escape without writing", async () => {
    render();
    await click("Sửa");
    type("abc");
    await press("Escape");
    expect(props.update).not.toHaveBeenCalled();
    expect(host.textContent).toContain(note.content);
  });
  it("updates on outside click and retains unrelated properties", async () => {
    render();
    await click("Sửa");
    type("M15");
    await act(async () => pointer(document.body, "pointerdown"));
    expect(props.update).toHaveBeenCalledWith(
      note,
      expect.objectContaining({
        content: "M15",
        properties: expect.objectContaining({ legacy: 1 }),
      }),
    );
  });
  it("keeps draft on revision conflict", async () => {
    render({ update: vi.fn().mockRejectedValue(Error("409")) });
    await click("Sửa");
    type("Nháp");
    await press("Enter", true);
    expect(get("[role=alert]").textContent).toBe("409");
    expect((get("textarea") as HTMLTextAreaElement).value).toBe("Nháp");
  });
  it("collapses, locks and honors the visibility switch", async () => {
    render();
    await click("Thu gọn");
    expect(get('[aria-label="Mở ghi chú"]')).toBeTruthy();
    await click("Khóa vị trí");
    expect(get('[title="Mở khóa"]')).toBeTruthy();
    act(() => useChartStore.getState().setShowNotes(false));
    expect(get(".chart-note")).toBeNull();
  });
  it("uses the original anchor plus the drag delta and writes only on release", async () => {
    render({
      drawings: [{ drawing: note, points: [{ ...point, x: 120, y: 150 }] }],
    });
    const paper = get(".cn-paper");
    paper.setPointerCapture = vi.fn();
    Object.defineProperty(get(".chart-note"), "offsetParent", { value: host });
    act(() => pointer(paper, "pointerdown"));
    act(() => pointer(paper, "pointermove", 115, 120));
    expect(props.update).not.toHaveBeenCalled();
    await act(async () => pointer(paper, "pointerup", 115, 120));
    expect(props.point).toHaveBeenCalledWith(135, 170);
    expect(props.update).toHaveBeenCalledTimes(1);
  });
  it("duplicates without modifying the source", async () => {
    render();
    Object.defineProperty(get(".chart-note"), "offsetParent", { value: host });
    await act(async () => {
      window.dispatchEvent(
        new KeyboardEvent("keydown", { key: "d", ctrlKey: true }),
      );
    });
    expect(props.create).toHaveBeenCalledWith(
      anchor,
      { legacy: 1, collapsed: false },
      note.content,
    );
    expect(props.update).not.toHaveBeenCalled();
  });
  it("keeps the width preview local until release", async () => {
    render();
    const paper = get(".cn-paper");
    paper.setPointerCapture = vi.fn();
    Object.defineProperty(get(".chart-note"), "offsetParent", { value: host });
    act(() => pointer(get("[data-resize]"), "pointerdown"));
    act(() => pointer(paper, "pointermove", 65, 100));
    expect(get(".chart-note").style.width).toBe("221px");
    expect(props.update).not.toHaveBeenCalled();
    await act(async () => pointer(paper, "pointerup", 65, 100));
    expect(props.update).toHaveBeenCalledWith(note, {
      properties: {
        legacy: 1,
        noteStyle: expect.objectContaining({ width: 221 }),
      },
    });
  });
  it("renders playback without editing controls", () => {
    render({ readOnly: true });
    expect(get(".cn-tools")).toBeNull();
    expect(host.textContent).toContain(note.content);
  });
});
