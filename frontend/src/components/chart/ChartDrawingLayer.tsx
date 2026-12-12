import { Lock, Trash2 } from "lucide-react";
import type { PointerEvent as ReactPointerEvent } from "react";
import type { ChartDrawing, VolumeProfileRow } from "../../types";

export type DrawingPoint = { x: number; y: number; price: number; time: string };
export type RenderedVolumeProfileRow = VolumeProfileRow & { y: number; height: number };
export type RenderedVolumeProfile = { rows: RenderedVolumeProfileRow[]; pocY: number; vahY: number; valY: number };
export type RenderedChartDrawing = { drawing: ChartDrawing; points: DrawingPoint[]; volumeProfile?: RenderedVolumeProfile };
export type MeasurePreview = { start: DrawingPoint; end: DrawingPoint };
export type FibExtensionPreview = { anchors: DrawingPoint[]; cursor: DrawingPoint };
export type PriceGuide = { y: number; price: number };

type Props = {
  drawings: RenderedChartDrawing[];
  measure: MeasurePreview | null;
  fibExtensionPreview: FibExtensionPreview | null;
  priceGuide: PriceGuide | null;
  plotWidth: number;
  selectedId: string | null;
  onSelect: (drawing: ChartDrawing) => void;
  onDelete: (drawing: ChartDrawing) => void;
  onMoveStart: (event: ReactPointerEvent<HTMLButtonElement>, drawing: ChartDrawing) => void;
  onRangeMoveStart: (event: ReactPointerEvent<HTMLButtonElement>, drawing: ChartDrawing, anchorIndex: number) => void;
};

const STANDARD_LEVELS = [0, 0.236, 0.382, 0.5, 0.618, 0.786, 1];
const OTE_LEVELS = [0, 0.5, 0.62, 0.705, 0.79, 1];
const EXTENSION_LEVELS = [0, 0.618, 1, 1.272, 1.618, 2, 2.618];

export function fibRetracementValue(origin: number, end: number, level: number): number {
  return end + (origin - end) * level;
}

export function fibExtensionValue(origin: number, end: number, retracementEnd: number, level: number): number {
  return retracementEnd + (end - origin) * level;
}

export function fibExtensionLineRange(impulseEndX: number, retracementEndX: number): { left: number; right: number } {
  return {
    left: Math.min(impulseEndX, retracementEndX),
    right: Math.max(impulseEndX, retracementEndX),
  };
}

export function volumeProfileBarWidth(rangeWidth: number, widthPct: number, magnitude: number, maxMagnitude: number): number {
  if (rangeWidth <= 0 || magnitude <= 0 || maxMagnitude <= 0) return 0;
  return rangeWidth * Math.min(100, Math.max(10, widthPct)) / 100 * magnitude / maxMagnitude;
}

export function ChartDrawingLayer({ drawings: allDrawings, measure, fibExtensionPreview, priceGuide, plotWidth, selectedId, onSelect, onDelete, onMoveStart, onRangeMoveStart }: Props) {
  const drawings = allDrawings.filter(({ drawing, points }) => {
    if (drawing.drawing_type !== "volume_profile_fixed_range" || points.length !== 2) return true;
    const left = Math.min(points[0].x, points[1].x);
    const right = Math.max(points[0].x, points[1].x);
    return right > left && right > 0 && left < plotWidth;
  });
  return (
    <div className="pointer-events-none absolute inset-0 z-[42]">
      <svg className="absolute inset-0 h-full w-full overflow-visible" aria-hidden="true">
        {drawings.map(({ drawing, points, volumeProfile }) => {
          const selected = drawing.id === selectedId;
          if (drawing.drawing_type === "horizontal_line" && points[0]) {
            return (
              <g key={drawing.id} className="pointer-events-auto cursor-pointer" onClick={() => onSelect(drawing)}>
                <line x1={0} x2={plotWidth} y1={points[0].y} y2={points[0].y} stroke={selected ? "#67e8f9" : "#94a3b8"} strokeWidth={selected ? 2 : 1} strokeDasharray="5 4" />
                <rect x={Math.max(4, plotWidth - 72)} y={points[0].y - 10} width={68} height={19} rx={4} fill="#111827" stroke={selected ? "#67e8f9" : "#475569"} />
                <text x={Math.max(8, plotWidth - 68)} y={points[0].y + 4} fill="#dbeafe" fontSize="11">{points[0].price.toFixed(2)}</text>
              </g>
            );
          }
          if (drawing.drawing_type === "fib_retracement" && points.length === 2) {
            const levels = drawing.properties.variant === "ote" ? OTE_LEVELS : STANDARD_LEVELS;
            const left = Math.min(points[0].x, points[1].x);
            const right = Math.max(points[0].x, points[1].x);
            return (
              <g key={drawing.id} className="pointer-events-auto cursor-pointer" onClick={() => onSelect(drawing)}>
                <line x1={points[0].x} x2={points[1].x} y1={points[0].y} y2={points[1].y} stroke="#64748b" strokeWidth="1" strokeDasharray="3 3" />
                {levels.map((level) => {
                  // Anchor 0 is the impulse origin and anchor 1 is its end.
                  // Retracement 0 therefore starts at the impulse end, while
                  // level 1 returns to the origin (TradingView convention).
                  const y = fibRetracementValue(points[0].y, points[1].y, level);
                  const price = fibRetracementValue(points[0].price, points[1].price, level);
                  const ote = drawing.properties.variant === "ote" && level >= 0.62 && level <= 0.79;
                  return (
                    <g key={level}>
                      <line x1={left} x2={right} y1={y} y2={y} stroke={ote ? "#fbbf24" : selected ? "#67e8f9" : "#a78bfa"} strokeWidth={ote || selected ? 1.5 : 1} opacity={0.9} />
                      <text x={right + 5} y={y + 4} fill={ote ? "#fde68a" : "#c4b5fd"} fontSize="10">{level.toFixed(3).replace(/0+$/, "").replace(/\.$/, "")} · {price.toFixed(2)}</text>
                    </g>
                  );
                })}
              </g>
            );
          }
          if (drawing.drawing_type === "fib_extension" && points.length === 3) {
            return <FibExtensionSvg key={drawing.id} points={points} plotWidth={plotWidth} selected={selected} onClick={() => onSelect(drawing)} />;
          }
          if (drawing.drawing_type === "volume_profile_fixed_range" && points.length === 2) {
            if (!volumeProfile) return null;
            return <VolumeProfileSvg key={drawing.id} drawing={drawing} points={points} profile={volumeProfile} selected={selected} onClick={() => onSelect(drawing)} />;
          }
          return null;
        })}
        {measure ? <MeasureSvg measure={measure} /> : null}
        {fibExtensionPreview ? <FibExtensionPreviewSvg preview={fibExtensionPreview} plotWidth={plotWidth} /> : null}
        {priceGuide ? (
          <g>
            <line x1={0} x2={plotWidth} y1={priceGuide.y} y2={priceGuide.y} stroke="#67e8f9" strokeDasharray="4 4" strokeWidth="1" opacity="0.9" />
            <rect x={Math.max(4, plotWidth - 72)} y={priceGuide.y - 10} width={68} height={19} rx={4} fill="#083344" stroke="#22d3ee" />
            <text x={Math.max(8, plotWidth - 68)} y={priceGuide.y + 4} fill="#cffafe" fontSize="11">{priceGuide.price.toFixed(2)}</text>
          </g>
        ) : null}
      </svg>

      {drawings.map(({ drawing, points }) => drawing.drawing_type === "note" && points[0] ? (
        <button
          key={drawing.id}
          className={`pointer-events-auto absolute max-w-64 -translate-y-full rounded-lg border px-3 py-2 text-left text-xs shadow-xl backdrop-blur ${
            drawing.id === selectedId ? "border-cyan-300 bg-cyan-950/95 text-cyan-50" : "border-amber-300/45 bg-[#19170f]/94 text-amber-50"
          }`}
          style={{ left: points[0].x + 7, top: points[0].y - 6 }}
          title="Click để chọn ghi chú"
          type="button"
          onClick={() => onSelect(drawing)}
          onPointerDown={(event) => onMoveStart(event, drawing)}
        >
          {drawing.locked ? <Lock className="mb-1 inline text-amber-300" size={11} /> : null}
          <span className="block whitespace-pre-wrap break-words">{drawing.content}</span>
        </button>
      ) : null)}

      {drawings.map(({ drawing, points, volumeProfile }) => {
        if (drawing.drawing_type !== "volume_profile_fixed_range" || points.length !== 2 || !volumeProfile) return null;
        const left = Math.min(points[0].x, points[1].x);
        const profileTop = Math.min(...volumeProfile.rows.map((row) => row.y));
        return (
          <button
            key={`${drawing.id}:tag`}
            aria-label="Select Volume Profile"
            className={`pointer-events-auto absolute z-[54] rounded border px-2 py-1 text-[10px] font-bold leading-none shadow-lg backdrop-blur transition-colors ${
              drawing.id === selectedId
                ? "border-cyan-200 bg-cyan-500/90 text-cyan-950"
                : "border-teal-300/60 bg-ink-950/90 text-teal-100 hover:border-cyan-200 hover:text-cyan-50"
            }`}
            style={{ left: Math.max(4, Math.min(left + 6, plotWidth - 34)), top: Math.max(4, profileTop + 6) }}
            title="Select Volume Profile"
            type="button"
            onClick={(event) => {
              event.stopPropagation();
              onSelect(drawing);
            }}
          >
            VP
          </button>
        );
      })}

      {drawings.map(({ drawing, points, volumeProfile }) => drawing.drawing_type === "volume_profile_fixed_range" && drawing.id === selectedId && volumeProfile && points.length === 2 ? (
        points.map((point, anchorIndex) => (
          <button
            key={`${drawing.id}:${anchorIndex}`}
            aria-label={anchorIndex === 0 ? "Move Volume Profile start" : "Move Volume Profile end"}
            className="pointer-events-auto absolute z-[55] hidden h-4 w-4 -translate-x-1/2 -translate-y-1/2 cursor-ew-resize rounded-full border-2 border-cyan-100 bg-cyan-500 shadow lg:block"
            style={{ left: point.x, top: (volumeProfile.rows[0]?.y ?? 20) + 8 }}
            type="button"
            onPointerDown={(event) => onRangeMoveStart(event, drawing, anchorIndex)}
          />
        ))
      ) : null)}

      {selectedId ? (
        <button
          className="pointer-events-auto absolute bottom-16 right-4 flex items-center gap-2 rounded-lg border border-rose-400/40 bg-rose-950/90 px-3 py-2 text-xs font-semibold text-rose-100 shadow-lg hover:bg-rose-900"
          type="button"
          onClick={() => {
            const selected = allDrawings.find((item) => item.drawing.id === selectedId)?.drawing;
            if (selected) onDelete(selected);
          }}
        >
          <Trash2 size={14} /> Xóa drawing
        </button>
      ) : null}
    </div>
  );
}

function VolumeProfileSvg({ drawing, points, profile, selected, onClick }: { drawing: ChartDrawing; points: DrawingPoint[]; profile: RenderedVolumeProfile; selected: boolean; onClick: () => void }) {
  const left = Math.min(points[0].x, points[1].x);
  const right = Math.max(points[0].x, points[1].x);
  const width = Math.max(4, right - left);
  const settings = drawing.volume_profile?.settings;
  const maxMagnitude = Math.max(1, ...profile.rows.map((row) => settings?.mode === "delta" ? Math.abs(row.delta) : row.total_volume));
  const placeRight = settings?.placement !== "left";
  const profileTop = Math.min(...profile.rows.map((row) => row.y));
  const profileBottom = Math.max(...profile.rows.map((row) => row.y + row.height));
  return (
    <g className="pointer-events-none">
      <rect
        x={left}
        y={profileTop}
        width={width}
        height={Math.max(1, profileBottom - profileTop)}
        fill="rgba(15,118,110,.025)"
        stroke={selected ? "#67e8f9" : "rgba(45,212,191,.35)"}
        strokeDasharray="4 3"
        pointerEvents="stroke"
        cursor="pointer"
        onClick={onClick}
      />
      {profile.rows.map((row) => {
        const magnitude = settings?.mode === "delta" ? Math.abs(row.delta) : row.total_volume;
        const barWidth = volumeProfileBarWidth(width, settings?.width_pct ?? 40, magnitude, maxMagnitude);
        const x = placeRight ? right - barWidth : left;
        if (settings?.mode === "up_down") {
          const upWidth = row.total_volume > 0 ? barWidth * row.up_volume / row.total_volume : 0;
          return (
            <g key={row.index}>
              <rect x={placeRight ? right - barWidth : left} y={row.y} width={barWidth - upWidth} height={row.height} fill={row.in_value_area ? "rgba(244,63,94,.52)" : "rgba(244,63,94,.22)"} />
              <rect x={placeRight ? right - upWidth : left + barWidth - upWidth} y={row.y} width={upWidth} height={row.height} fill={row.in_value_area ? "rgba(16,185,129,.58)" : "rgba(16,185,129,.25)"} />
            </g>
          );
        }
        const positive = settings?.mode !== "delta" || row.delta >= 0;
        return <rect key={row.index} x={x} y={row.y} width={barWidth} height={row.height} fill={row.in_value_area ? (positive ? "rgba(20,184,166,.58)" : "rgba(244,63,94,.56)") : (positive ? "rgba(20,184,166,.24)" : "rgba(244,63,94,.22)")} />;
      })}
      {settings?.show_poc !== false ? <line x1={left} x2={right} y1={profile.pocY} y2={profile.pocY} stroke="#fbbf24" strokeWidth="1.5" /> : null}
      {settings?.show_vah !== false ? <line x1={left} x2={right} y1={profile.vahY} y2={profile.vahY} stroke="#a78bfa" strokeWidth="1" strokeDasharray="4 3" /> : null}
      {settings?.show_val !== false ? <line x1={left} x2={right} y1={profile.valY} y2={profile.valY} stroke="#fb7185" strokeWidth="1" strokeDasharray="4 3" /> : null}
    </g>
  );
}

function FibExtensionSvg({ points, plotWidth, selected, onClick }: { points: DrawingPoint[]; plotWidth: number; selected: boolean; onClick: () => void }) {
  const [origin, end, retracementEnd] = points;
  const { left, right } = fibExtensionLineRange(end.x, retracementEnd.x);
  const labelX = Math.min(right + 5, Math.max(5, plotWidth - 118));
  return (
    <g className="pointer-events-auto cursor-pointer" onClick={onClick}>
      <polyline points={`${origin.x},${origin.y} ${end.x},${end.y} ${retracementEnd.x},${retracementEnd.y}`} fill="none" stroke={selected ? "#67e8f9" : "#64748b"} strokeWidth={selected ? 1.5 : 1} strokeDasharray="3 3" />
      {EXTENSION_LEVELS.map((level) => {
        const y = fibExtensionValue(origin.y, end.y, retracementEnd.y, level);
        const price = fibExtensionValue(origin.price, end.price, retracementEnd.price, level);
        const major = level === 1 || level === 1.618;
        return (
          <g key={level}>
            <line x1={left} x2={right} y1={y} y2={y} stroke={selected ? "#67e8f9" : major ? "#34d399" : "#6ee7b7"} strokeWidth={major || selected ? 1.5 : 1} opacity={major ? 0.95 : 0.76} />
            <text x={labelX} y={y - 4} fill={major ? "#a7f3d0" : "#6ee7b7"} fontSize="10">{formatFibLevel(level)} · {price.toFixed(2)}</text>
          </g>
        );
      })}
    </g>
  );
}

function FibExtensionPreviewSvg({ preview, plotWidth }: { preview: FibExtensionPreview; plotWidth: number }) {
  const points = [...preview.anchors, preview.cursor];
  if (preview.anchors.length === 1) {
    return <line x1={points[0].x} y1={points[0].y} x2={points[1].x} y2={points[1].y} stroke="#6ee7b7" strokeWidth="1.5" strokeDasharray="4 3" />;
  }
  return <FibExtensionSvg points={points} plotWidth={plotWidth} selected={false} onClick={() => undefined} />;
}

function formatFibLevel(level: number): string {
  return level.toFixed(3).replace(/0+$/, "").replace(/\.$/, "");
}

function MeasureSvg({ measure }: { measure: MeasurePreview }) {
  const delta = measure.end.price - measure.start.price;
  const percent = measure.start.price === 0 ? 0 : (delta / measure.start.price) * 100;
  const minutes = Math.round(Math.abs(Date.parse(measure.end.time) - Date.parse(measure.start.time)) / 60_000);
  const duration = minutes >= 1_440 ? `${(minutes / 1_440).toFixed(1)}d` : minutes >= 60 ? `${(minutes / 60).toFixed(1)}h` : `${minutes}m`;
  const x = Math.min(measure.start.x, measure.end.x);
  const y = Math.min(measure.start.y, measure.end.y);
  const width = Math.max(1, Math.abs(measure.end.x - measure.start.x));
  const height = Math.max(1, Math.abs(measure.end.y - measure.start.y));
  return (
    <g>
      <rect x={x} y={y} width={width} height={height} fill={delta >= 0 ? "rgba(16,185,129,.13)" : "rgba(244,63,94,.13)"} stroke={delta >= 0 ? "#34d399" : "#fb7185"} strokeWidth="1" strokeDasharray="4 3" />
      <line x1={measure.start.x} y1={measure.start.y} x2={measure.end.x} y2={measure.end.y} stroke={delta >= 0 ? "#34d399" : "#fb7185"} strokeWidth="1.5" />
      <rect x={x + 5} y={y + 5} width={132} height={48} rx={5} fill="#0f172a" stroke="#475569" />
      <text x={x + 12} y={y + 19} fill="#e2e8f0" fontSize="11">Δ {delta >= 0 ? "+" : ""}{delta.toFixed(2)}</text>
      <text x={x + 12} y={y + 33} fill={delta >= 0 ? "#6ee7b7" : "#fda4af"} fontSize="11">{percent >= 0 ? "+" : ""}{percent.toFixed(2)}%</text>
      <text x={x + 12} y={y + 47} fill="#94a3b8" fontSize="10">Khoảng thời gian {duration}</text>
    </g>
  );
}
