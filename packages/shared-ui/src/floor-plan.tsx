"use client";

import type { KeyboardEvent, PointerEvent } from "react";
import { forwardRef } from "react";

import { cn } from "./primitives";

/** A drawn floor plan (D116): the manager's designer, the host's live floor and the guest's
 * table picker all use this one drawing. It only shows and reports; the server decides which
 * table is free. */
export type PlanObject = {
  kind: string;
  shape: string;
  x: number;
  y: number;
  w: number;
  h: number;
  rotation: number;
  label?: string | null;
  resource_id?: string | null;
};

export type TableLook = {
  label: string;
  /** A second, smaller line: seats, or the party sitting there. */
  sub?: string;
  /** Read out with the label, e.g. "free, seats 4". */
  description?: string;
  tone?: "free" | "busy" | "soon" | "off" | "selected";
};

const TABLE: Record<NonNullable<TableLook["tone"]>, string> = {
  free: "fill-good-bg stroke-good",
  busy: "fill-crit-bg stroke-crit",
  soon: "fill-warn-bg stroke-warn",
  off: "fill-surface-2 stroke-line",
  selected: "fill-blue stroke-blue",
};
const THING: Record<string, string> = {
  wall: "fill-muted",
  zone: "fill-tint stroke-line",
  door: "fill-surface stroke-muted",
  window: "fill-tint-teal stroke-teal",
  bar: "fill-brand",
  plant: "fill-good-bg stroke-green",
  label: "fill-transparent",
  stairs: "fill-surface-2 stroke-muted",
  lift: "fill-surface-2 stroke-muted",
  kitchen: "fill-warn-bg stroke-warn",
  till: "fill-tint stroke-blue",
  toilets: "fill-surface-2 stroke-line",
};

type Props = {
  width: number;
  height: number;
  objects: PlanObject[];
  title: string;
  /** How each table looks, by its resource id. A table missing here is drawn as unavailable. */
  tables: Record<string, TableLook>;
  /** Called for tables whose tone is not "off"; without it the plan is a picture. */
  onTable?: (resourceId: string) => void;
  /** Designer only: every object can be grabbed, and one is outlined. */
  editing?: { selected: number | null; onGrab: (index: number, e: PointerEvent<SVGGElement>) => void; onKey: (index: number, e: KeyboardEvent<SVGGElement>) => void };
  className?: string;
  onPointerMove?: (e: PointerEvent<SVGSVGElement>) => void;
  onPointerUp?: (e: PointerEvent<SVGSVGElement>) => void;
};

export const FloorPlanDrawing = forwardRef<SVGSVGElement, Props>(function FloorPlanDrawing(
  { width, height, objects, title, tables, onTable, editing, className, onPointerMove, onPointerUp },
  ref,
) {
  return (
    <svg
      ref={ref}
      viewBox={`0 0 ${width} ${height}`}
      role="group"
      aria-label={title}
      className={cn("w-full rounded-xl border border-line bg-surface", editing ? "touch-none" : "", className)}
      onPointerMove={onPointerMove}
      onPointerUp={onPointerUp}
    >
      {objects.map((o, i) => {
        const isTable = o.kind === "table";
        const look = isTable ? tables[o.resource_id ?? ""] : undefined;
        const tone = look?.tone ?? "off";
        const clickable = Boolean(isTable && onTable && o.resource_id && tone !== "off");
        const text = isTable ? (look?.label ?? o.label ?? "") : (o.label ?? "");
        const cx = o.x + o.w / 2;
        const cy = o.y + o.h / 2;
        const shape = cn(isTable ? TABLE[tone] : (THING[o.kind] ?? "fill-surface-2"), editing?.selected === i && "stroke-blue");
        const stroke = editing?.selected === i ? 6 : isTable ? 3 : 2;
        const press = clickable ? () => onTable?.(o.resource_id as string) : undefined;
        const ink = tone === "selected" && isTable ? "fill-white" : o.kind === "bar" ? "fill-on-brand" : "fill-ink";
        const size = Math.max(12, Math.min(22, Math.min(o.w, o.h) / (isTable ? 3.4 : 1.6)));
        return (
          <g
            key={isTable && o.resource_id ? o.resource_id : `${o.kind}-${i}`}
            transform={o.rotation ? `rotate(${o.rotation} ${cx} ${cy})` : undefined}
            role={clickable || editing ? "button" : undefined}
            tabIndex={clickable || editing ? 0 : undefined}
            aria-label={clickable ? `${text}${look?.description ? `, ${look.description}` : ""}` : editing ? text || o.kind : undefined}
            aria-pressed={clickable ? tone === "selected" : editing ? editing.selected === i : undefined}
            className={cn(clickable && "cursor-pointer", editing && "cursor-move", "outline-offset-2 focus-visible:outline-2 focus-visible:outline-blue")}
            onClick={press}
            onPointerDown={editing ? (e) => editing.onGrab(i, e) : undefined}
            onKeyDown={(e) => {
              if (editing) editing.onKey(i, e);
              else if (press && (e.key === "Enter" || e.key === " ")) {
                e.preventDefault();
                press();
              }
            }}
          >
            {o.shape === "circle" ? (
              <ellipse cx={cx} cy={cy} rx={o.w / 2} ry={o.h / 2} className={shape} strokeWidth={stroke} />
            ) : (
              <rect x={o.x} y={o.y} width={o.w} height={o.h} rx={isTable ? 12 : o.kind === "zone" ? 16 : 3} className={shape} strokeWidth={stroke} />
            )}
            {o.kind === "stairs"
              ? [1, 2, 3, 4, 5].map((n) => (
                  <line key={n} x1={o.x} x2={o.x + o.w} y1={o.y + (o.h * n) / 6} y2={o.y + (o.h * n) / 6} className="stroke-muted" strokeWidth={1.5} />
                ))
              : null}
            {text ? (
              <text
                x={cx}
                y={o.kind === "zone" ? o.y + 24 : look?.sub ? cy - size * 0.35 : cy}
                textAnchor="middle"
                dominantBaseline="middle"
                fontSize={o.kind === "zone" ? 18 : size}
                className={cn("pointer-events-none select-none font-semibold", o.kind === "zone" ? "fill-muted" : ink)}
              >
                {text}
              </text>
            ) : null}
            {look?.sub ? (
              <text x={cx} y={cy + size * 0.75} textAnchor="middle" dominantBaseline="middle" fontSize={Math.max(11, size * 0.7)} className={cn("pointer-events-none select-none", ink)}>
                {look.sub}
              </text>
            ) : null}
          </g>
        );
      })}
    </svg>
  );
});
