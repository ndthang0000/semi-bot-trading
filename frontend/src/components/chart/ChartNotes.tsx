import {
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type PointerEvent,
} from "react";
import {
  Bold,
  Check,
  Copy,
  EyeOff,
  Italic,
  Lock,
  NotebookPen,
  Pencil,
  Settings2,
  Trash2,
  Unlock,
  X,
} from "lucide-react";
import type { ChartDrawing, ChartDrawingAnchor } from "../../types";
import { useChartStore } from "../../store/chartStore";
import type { DrawingPoint, RenderedChartDrawing } from "./ChartDrawingLayer";
import type { PendingChartNote } from "./ChartDrawingControls";
import "./chartNotes.css";

const palette = [
  "#f8fafc",
  "#5ee3a1",
  "#ff818d",
  "#ffd166",
  "#74baff",
  "#c4a1ff",
];
const sizes = [12, 14, 16, 18, 20, 24];
const storageKey = "chart.note.style.v1";
const clamp = (n: number, lo: number, hi: number) =>
  Math.max(lo, Math.min(n, hi));
export function noteStyle(raw: unknown) {
  const s = (raw && typeof raw === "object" ? raw : {}) as Record<
    string,
    unknown
  >;
  return {
    width: clamp(Number(s.width) || 256, 140, 640),
    size: sizes.includes(Number(s.size)) ? Number(s.size) : 14,
    color: palette.find((c) => c === s.color) ?? palette[0],
    bold: s.bold === true,
    italic: s.italic === true,
    border: s.border !== false,
    opacity: typeof s.opacity === "number" ? clamp(s.opacity, 0, 100) : 94,
  };
}
type Format = ReturnType<typeof noteStyle>;
function defaults() {
  try {
    return noteStyle(JSON.parse(localStorage.getItem(storageKey) || "{}"));
  } catch {
    return noteStyle(null);
  }
}
function remember(style: Format) {
  try {
    localStorage.setItem(storageKey, JSON.stringify(style));
  } catch {
    /* Private storage unavailable */
  }
}
type Patch = Partial<
  Pick<ChartDrawing, "content" | "anchors" | "locked" | "properties">
>;
type Props = {
  drawings: RenderedChartDrawing[];
  pending: PendingChartNote | null;
  selected: string | null;
  width: number;
  height: number;
  readOnly: boolean;
  select: (id: string | null) => void;
  cancel: () => void;
  create: (
    anchor: ChartDrawingAnchor,
    properties: ChartDrawing["properties"],
    content: string,
  ) => Promise<ChartDrawing | null>;
  update: (drawing: ChartDrawing, patch: Patch) => Promise<ChartDrawing>;
  remove: (drawing: ChartDrawing) => void;
  point: (clientX: number, clientY: number) => DrawingPoint | null;
};

export function ChartNotes(props: Props) {
  const visible = useChartStore((s) => s.showNotes);
  return (
    <>
      {visible &&
        props.drawings.map(({ drawing, points }) =>
          drawing.drawing_type === "note" && points[0] ? (
            <Card
              key={drawing.id}
              ctx={props}
              drawing={drawing}
              point={points[0]}
            />
          ) : null,
        )}
      {props.pending && !props.readOnly && (
        <Card key="new" ctx={props} point={props.pending} />
      )}
    </>
  );
}

type Gesture = {
  id: number;
  x: number;
  y: number;
  resize: boolean;
  width: number;
  left: number;
  top: number;
};
function Card({
  ctx,
  drawing,
  point,
}: {
  ctx: Props;
  drawing?: ChartDrawing;
  point: { x: number; y: number };
}) {
  const root = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const gesture = useRef<Gesture | null>(null);
  const busy = useRef(false);
  const [saved, setSaved] = useState(drawing);
  const current =
    saved && drawing && saved.revision > drawing.revision ? saved : drawing;
  const [draft, setDraft] = useState<{
    base?: ChartDrawing;
    text: string;
    style: Format;
  } | null>(() => (drawing ? null : { text: "", style: defaults() }));
  const editing = !!draft && !ctx.readOnly;
  const active =
    editing || (!!current && current.id === ctx.selected && !ctx.readOnly);
  const [more, setMore] = useState(false);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const [preview, setPreview] = useState<{
    dx: number;
    dy: number;
    revision: number;
  } | null>(null);
  const [drag, setDrag] = useState<{
    dx: number;
    dy: number;
    width?: number;
  } | null>(null);
  const [opacity, setOpacity] = useState<number>();
  const [height, setHeight] = useState(40);
  const [keyboard, setKeyboard] = useState(0);
  const style = draft?.style ?? noteStyle(current?.properties.noteStyle);
  const collapsed = current?.properties.collapsed === true && !editing;
  const text = draft?.text ?? current?.content ?? "";
  const plot = Math.max(ctx.width, 1);
  const bottom = Math.max(48, ctx.height - keyboard - 32);
  const width = collapsed
    ? 32
    : Math.min(drag?.width ?? style.width, plot - 12);
  const offset =
    preview && preview.revision === drawing?.revision ? preview : drag;
  const x = point.x + (offset?.dx ?? 0);
  const y = point.y + (offset?.dy ?? 0);
  const left = clamp(x + 7, 6, plot - width - 6);
  const toolWidth = Math.min(318, plot - 12);
  const compact = plot < 500;
  const toolHeight = (more ? 158 : 46) + (compact ? 24 : 0);
  const naturalTop = clamp(y - height - 6, 5, bottom - height);
  const needsSpace =
    active &&
    !drag &&
    naturalTop < toolHeight + 9 &&
    naturalTop + height + toolHeight + 6 > bottom;
  const top = needsSpace
    ? Math.max(5, bottom - height - toolHeight - 6)
    : naturalTop;
  const toolTop = clamp(
    top > toolHeight + 8 ? top - toolHeight - 5 : top + height + 5,
    3,
    bottom - toolHeight,
  );
  useLayoutEffect(() => {
    const el = root.current;
    if (!el) return;
    const measure = () => setHeight(el.offsetHeight);
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    return () => observer.disconnect();
  }, []);
  useLayoutEffect(() => {
    const el = input.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = el.scrollHeight + "px";
  }, [editing, text, width, style.size, style.bold, style.italic]);
  useEffect(() => {
    if (!editing) {
      setKeyboard(0);
      return;
    }
    const vv = window.visualViewport;
    const sync = () => {
      const bounds = root.current?.offsetParent?.getBoundingClientRect();
      if (bounds && vv)
        setKeyboard(Math.max(0, bounds.bottom - vv.height - vv.offsetTop));
    };
    sync();
    vv?.addEventListener("resize", sync);
    vv?.addEventListener("scroll", sync);
    return () => {
      vv?.removeEventListener("resize", sync);
      vv?.removeEventListener("scroll", sync);
    };
  }, [editing]);
  function dismiss() {
    setMore(false);
    setError("");
    setDraft(null);
    if (!current) ctx.cancel();
    else if (ctx.selected === current.id) ctx.select(null);
  }
  async function patch(changes: Patch, base = current) {
    if (!base || busy.current || ctx.readOnly) return false;
    busy.current = true;
    setSaving(true);
    setError("");
    try {
      const next = await ctx.update(base, changes);
      if (!next) throw Error("Không lưu được ghi chú");
      setSaved(next);
      return true;
    } catch (e) {
      setError(e instanceof Error ? e.message : "Không lưu được ghi chú");
      return false;
    } finally {
      busy.current = false;
      setSaving(false);
    }
  }
  async function commit() {
    if (!draft || busy.current || ctx.readOnly) return;
    const content = draft.text.trim();
    if (!content) {
      dismiss();
      return;
    }
    if (draft.base) {
      const base = draft.base;
      if (
        content !== base.content ||
        JSON.stringify(style) !==
          JSON.stringify(noteStyle(base.properties.noteStyle))
      ) {
        if (
          !(await patch(
            { content, properties: { ...base.properties, noteStyle: style } },
            base,
          ))
        )
          return;
      }
    } else if (ctx.pending) {
      busy.current = true;
      setSaving(true);
      try {
        if (
          !(await ctx.create(ctx.pending.anchor, { noteStyle: style }, content))
        ) {
          setError("Chưa lưu được. Hãy thử lại.");
          return;
        }
      } finally {
        busy.current = false;
        setSaving(false);
      }
    }
    remember(style);
    dismiss();
  }
  async function format(change: Partial<Format>) {
    const next = { ...style, ...change };
    if (draft) setDraft({ ...draft, style: next });
    else if (
      current &&
      (await patch({ properties: { ...current.properties, noteStyle: next } }))
    )
      remember(next);
  }
  function edit() {
    if (!current || ctx.readOnly || busy.current || editing) return;
    ctx.select(current.id);
    setDraft({ base: current, text: current.content ?? "", style });
    setMore(false);
  }
  async function copy() {
    if (!current || busy.current) return;
    const rect = root.current?.offsetParent?.getBoundingClientRect();
    const dest =
      rect &&
      ctx.point(rect.left + x, rect.top + y + (y + 36 < bottom ? 36 : -36));
    if (!dest) return;
    busy.current = true;
    try {
      await ctx.create(
        { time: dest.time, price: dest.price },
        { ...current.properties, collapsed: false },
        text,
      );
    } finally {
      busy.current = false;
    }
  }
  useEffect(() => {
    if (!active || root.current?.hidden) {
      setMore(false);
      return;
    }
    const outside = (e: globalThis.PointerEvent) => {
      if (root.current?.contains(e.target as Node) || busy.current) return;
      if (editing) void commit();
      else dismiss();
    };
    const keys = (e: KeyboardEvent) => {
      if (e.isComposing || e.keyCode === 229) return;
      if (editing) {
        if (
          e.key !== "Escape" &&
          !(e.key === "Enter" && (e.ctrlKey || e.metaKey))
        )
          return;
        e.preventDefault();
        e.stopImmediatePropagation();
        if (!busy.current) {
          if (e.key === "Escape") dismiss();
          else void commit();
        }
      } else if (
        (e.ctrlKey || e.metaKey) &&
        e.key.toLowerCase() === "d" &&
        !(e.target as HTMLElement)?.closest?.(
          "input,textarea,[contenteditable]",
        )
      ) {
        e.preventDefault();
        e.stopImmediatePropagation();
        void copy();
      }
    };
    document.addEventListener("pointerdown", outside, true);
    window.addEventListener("keydown", keys, true);
    return () => {
      document.removeEventListener("pointerdown", outside, true);
      window.removeEventListener("keydown", keys, true);
    };
  });
  function start(e: PointerEvent<HTMLDivElement>) {
    if (!current || editing || ctx.readOnly || e.button !== 0 || !e.isPrimary)
      return;
    e.stopPropagation();
    ctx.select(current.id);
    if (current.locked || busy.current || collapsed) return;
    const rect = root.current!.offsetParent!.getBoundingClientRect();
    gesture.current = {
      id: e.pointerId,
      x: e.clientX,
      y: e.clientY,
      width,
      resize: !!(e.target as HTMLElement).closest("[data-resize]"),
      left: rect.left + x,
      top: rect.top + y,
    };
    e.currentTarget.setPointerCapture(e.pointerId);
  }
  function delta(e: PointerEvent<HTMLDivElement>) {
    const g = gesture.current;
    if (!g || g.id !== e.pointerId) return null;
    const dx = e.clientX - g.x,
      dy = e.clientY - g.y;
    if (Math.hypot(dx, dy) < 4) return null;
    return g.resize
      ? { dx: 0, dy: 0, width: Math.round(clamp(g.width + dx, 140, 640)) }
      : {
          dx: clamp(dx, -point.x, plot - point.x),
          dy: clamp(dy, -point.y, bottom - point.y),
        };
  }
  async function finish(e: PointerEvent<HTMLDivElement>) {
    const g = gesture.current,
      d = delta(e);
    gesture.current = null;
    if (d && g) {
      if (d.width) await format({ width: d.width });
      else {
        const dest = ctx.point(g.left + d.dx, g.top + d.dy);
        if (dest && drawing) {
          setDrag(null);
          setPreview({ ...d, revision: drawing.revision });
          if (
            !(await patch({
              anchors: [{ time: dest.time, price: dest.price }],
            }))
          )
            setPreview(null);
        }
      }
    }
    setDrag(null);
  }
  const hidden =
    !editing && !drag && (x < 0 || x > plot || y < 0 || y > ctx.height);
  return (
    <div
      ref={root}
      className="chart-note"
      hidden={hidden}
      style={{
        left,
        top,
        width,
        zIndex: active ? 85 : 46,
        pointerEvents: ctx.readOnly ? "none" : "auto",
      }}
      onClick={(e) => e.stopPropagation()}
      onPointerDown={(e) => e.stopPropagation()}
    >
      <div
        className="cn-paper"
        data-selected={active}
        data-editing={editing}
        style={{
          color: style.color,
          fontSize: style.size,
          fontWeight: style.bold ? 700 : 400,
          fontStyle: style.italic ? "italic" : "normal",
          background: collapsed
            ? "#162233"
            : "rgb(12 18 27 / " + (opacity ?? style.opacity) + "%)",
          borderColor:
            style.border || collapsed ? style.color + "66" : "transparent",
          cursor: editing
            ? "text"
            : current?.locked
              ? "pointer"
              : drag
                ? "grabbing"
                : "grab",
          maxHeight: Math.max(44, bottom - (active ? toolHeight + 16 : 12)),
        }}
        onPointerDown={start}
        onPointerMove={(e) => {
          if (gesture.current) setDrag(delta(e));
        }}
        onPointerUp={finish}
        onPointerCancel={() => {
          gesture.current = null;
          setDrag(null);
        }}
        onDoubleClick={edit}
      >
        {editing ? (
          <textarea
            autoFocus
            ref={input}
            rows={1}
            aria-label="Nội dung ghi chú"
            maxLength={2000}
            placeholder="Nhập ghi chú…"
            value={text}
            readOnly={saving}
            onKeyDown={(e) => e.stopPropagation()}
            onChange={(e) => setDraft({ ...draft!, text: e.target.value })}
          />
        ) : collapsed ? (
          <button
            title={text}
            aria-label="Mở ghi chú"
            onClick={() =>
              void patch({
                properties: { ...current!.properties, collapsed: false },
              })
            }
          >
            <NotebookPen size={16} />
          </button>
        ) : (
          <div
            role="button"
            tabIndex={ctx.readOnly ? -1 : 0}
            title="Nhấp đúp để sửa · Kéo để di chuyển"
            onKeyDown={(e) => {
              if (e.key === "Enter") edit();
            }}
          >
            {current?.locked && <Lock size={12} className="mr-1 inline" />}
            {text}
          </div>
        )}
        {active && !editing && !collapsed && !current?.locked && (
          <span data-resize title="Kéo để đổi chiều rộng" />
        )}
      </div>
      {active && !drag && (
        <div
          className="cn-tools"
          style={{
            top: toolTop - top,
            left: clamp(left, 6, plot - toolWidth - 6) - left,
            width: toolWidth,
            maxHeight: Math.max(42, bottom - toolTop),
            overflowY: "auto",
          }}
        >
          <div
            className="cn-actions"
            onMouseDown={(e) => {
              if ((e.target as Element).closest("button")) e.preventDefault();
            }}
          >
            {!editing && (
              <button title="Sửa" onClick={edit}>
                <Pencil size={15} />
              </button>
            )}
            <select
              aria-label="Cỡ chữ"
              value={style.size}
              onChange={(e) => void format({ size: Number(e.target.value) })}
            >
              {sizes.map((n) => (
                <option key={n}>{n}</option>
              ))}
            </select>
            <button
              title="Đậm"
              aria-pressed={style.bold}
              onClick={() => void format({ bold: !style.bold })}
            >
              <Bold size={15} />
            </button>
            <button
              title="Nghiêng"
              aria-pressed={style.italic}
              onClick={() => void format({ italic: !style.italic })}
            >
              <Italic size={15} />
            </button>
            <button
              title="Màu và nền"
              aria-pressed={more}
              onClick={() => setMore(!more)}
            >
              <Settings2 size={16} color={style.color} />
            </button>
            {editing ? (
              <>
                <button title="Hủy (Esc)" disabled={saving} onClick={dismiss}>
                  <X size={16} />
                </button>
                <button
                  title="Lưu (Ctrl+Enter)"
                  disabled={saving}
                  className="cn-save"
                  onClick={() => void commit()}
                >
                  <Check size={17} />
                </button>
              </>
            ) : (
              current && (
                <>
                  <button
                    title={current.locked ? "Mở khóa" : "Khóa vị trí"}
                    aria-pressed={current.locked}
                    onClick={() => void patch({ locked: !current.locked })}
                  >
                    {current.locked ? <Lock size={15} /> : <Unlock size={15} />}
                  </button>
                  <button
                    title={collapsed ? "Mở rộng" : "Thu gọn"}
                    onClick={() =>
                      void patch({
                        properties: {
                          ...current.properties,
                          collapsed: !collapsed,
                        },
                      })
                    }
                  >
                    <EyeOff size={15} />
                  </button>
                  <button title="Nhân bản (Ctrl+D)" onClick={() => void copy()}>
                    <Copy size={15} />
                  </button>
                  <button
                    title="Xóa"
                    disabled={saving}
                    className="cn-delete"
                    onClick={() => ctx.remove(current)}
                  >
                    <Trash2 size={15} />
                  </button>
                </>
              )
            )}
          </div>
          {more && (
            <div className="cn-options">
              <div>
                {palette.map((color, i) => (
                  <button
                    key={color}
                    title={
                      ["Trắng", "Xanh lá", "Đỏ", "Vàng", "Xanh dương", "Tím"][i]
                    }
                    aria-pressed={style.color === color}
                    onClick={() => void format({ color })}
                  >
                    <span style={{ background: color }} />
                  </button>
                ))}
              </div>
              <div>
                <button
                  aria-pressed={!style.opacity && !style.border}
                  onClick={() => void format({ opacity: 0, border: false })}
                >
                  Text
                </button>
                <button
                  aria-pressed={!!style.opacity}
                  onClick={() => void format({ opacity: 94, border: true })}
                >
                  Note
                </button>
                <button
                  aria-pressed={style.border}
                  onClick={() => void format({ border: !style.border })}
                >
                  Viền
                </button>
              </div>
              <label>
                Nền{" "}
                <input
                  type="range"
                  min="0"
                  max="100"
                  value={opacity ?? style.opacity}
                  onChange={(e) => {
                    setOpacity(Number(e.target.value));
                  }}
                  onPointerUp={(e) => {
                    void format({
                      opacity: Number(e.currentTarget.value),
                    }).finally(() => setOpacity(undefined));
                  }}
                  onKeyUp={(e) => {
                    void format({
                      opacity: Number(e.currentTarget.value),
                    }).finally(() => setOpacity(undefined));
                  }}
                />
                {opacity ?? style.opacity}%
              </label>
            </div>
          )}
          {error && <div role="alert">{error}</div>}
        </div>
      )}
    </div>
  );
}
