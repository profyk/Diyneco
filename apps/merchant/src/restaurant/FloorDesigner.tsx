"use client";

import { type components, ok } from "@diyneco/api-client";
import { Button, Dialog, ErrorNotice, Field, FloorPlanDrawing, Input, type PlanObject, Select, Skeleton } from "@diyneco/shared-ui";
import { useQuery } from "@tanstack/react-query";
import { type KeyboardEvent, type PointerEvent, useRef, useState } from "react";

import { useAction } from "../common";
import { useSession } from "../session";

// Drawing a floor plan (D116). Every save is a new version on the server; if someone else saved
// first, nothing is overwritten and the editor says so. Works with a mouse, touch and the keyboard.

type Outlet = components["schemas"]["OutletOut"];
type Plan = components["schemas"]["FloorPlanOut"];
type Kind = components["schemas"]["PlanObject"]["kind"];

const GRID = 10;
const THINGS: { kind: Kind; text: string; w: number; h: number; label?: string }[] = [
  { kind: "wall", text: "Wall", w: 300, h: 12 },
  { kind: "door", text: "Door", w: 80, h: 20, label: "Door" },
  { kind: "window", text: "Window", w: 160, h: 12 },
  { kind: "bar", text: "Bar", w: 240, h: 60, label: "Bar" },
  { kind: "stairs", text: "Stairs", w: 90, h: 130, label: "Up" },
  { kind: "lift", text: "Lift", w: 80, h: 80, label: "Lift" },
  { kind: "kitchen", text: "Kitchen", w: 260, h: 120, label: "Kitchen" },
  { kind: "till", text: "Till", w: 90, h: 60, label: "Till" },
  { kind: "toilets", text: "Toilets", w: 120, h: 80, label: "Toilets" },
  { kind: "zone", text: "Area", w: 360, h: 260, label: "Terrace" },
  { kind: "plant", text: "Plant", w: 40, h: 40 },
  { kind: "label", text: "Text", w: 160, h: 40, label: "Text" },
];

const LEVELS: { value: number; text: string }[] = [
  { value: -2, text: "Basement 2" },
  { value: -1, text: "Downstairs" },
  { value: 0, text: "Ground floor" },
  { value: 1, text: "Upstairs" },
  { value: 2, text: "Floor 2" },
  { value: 3, text: "Floor 3" },
  { value: 4, text: "Floor 4" },
  { value: 5, text: "Floor 5" },
];

const clamp = (n: number, low: number, high: number) => Math.max(low, Math.min(high, n));
const snap = (n: number) => Math.round(n / GRID) * GRID;

export function FloorPlans({ outlet }: { outlet: Outlet }) {
  const { api } = useSession();
  const [editing, setEditing] = useState<Plan | "new" | null>(null);
  const q = useQuery({
    queryKey: ["floor-plans", outlet.id],
    queryFn: () => ok(api.GET("/api/v1/outlets/{outlet_id}/floor-plans", { params: { path: { outlet_id: outlet.id } } })),
  });
  const plans = q.data?.data ?? [];
  return (
    <div className="mt-5 grid gap-3 border-t border-line pt-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="font-semibold">Floor plans</h3>
          <p className="text-sm text-muted">One drawing per room or level: inside, upstairs, downstairs, terrace. Hosts see it live, and guests choose a table on it when you allow that.</p>
        </div>
        <Button variant="secondary" onClick={() => setEditing("new")}>Draw a floor plan</Button>
      </div>
      <ErrorNotice error={q.error} />
      {q.isLoading ? <Skeleton className="h-20" /> : null}
      <div className="grid gap-3 md:grid-cols-2">
        {plans.map((p) => (
          <button key={p.id} type="button" onClick={() => setEditing(p)} className="grid gap-2 text-left" aria-label={`Edit ${p.name}`}>
            <FloorPlanDrawing width={p.width} height={p.height} objects={p.objects} title={p.name} tables={labels(outlet)} className="pointer-events-none" />
            <span className="text-sm font-medium">{p.name} <span className="font-normal text-muted">· {p.level_name} · version {p.number}</span></span>
          </button>
        ))}
      </div>
      {editing ? <Editor key={editing === "new" ? "new" : editing.id} outlet={outlet} plan={editing === "new" ? null : editing} others={plans.filter((p) => editing === "new" || p.id !== editing.id)} onClose={() => setEditing(null)} /> : null}
    </div>
  );
}

function labels(outlet: Outlet) {
  return Object.fromEntries((outlet.resources ?? []).map((r) => [r.id, { label: r.label, sub: `${r.max_capacity}`, tone: "free" as const }]));
}

function Editor({ outlet, plan, others, onClose }: { outlet: Outlet; plan: Plan | null; others: Plan[]; onClose: () => void }) {
  const { api } = useSession();
  const svg = useRef<SVGSVGElement>(null);
  const drag = useRef<{ index: number; dx: number; dy: number } | null>(null);
  const [name, setName] = useState(plan?.name ?? (others.length ? "" : "Inside"));
  const [size, setSize] = useState({ width: plan?.width ?? 1000, height: plan?.height ?? 600 });
  const [level, setLevel] = useState(plan?.level ?? 0);
  const [fresh, setFresh] = useState({ label: "", seats: "4" });
  const [objects, setObjects] = useState<PlanObject[]>(plan?.objects ?? []);
  const [selected, setSelected] = useState<number | null>(null);
  const placed = new Set([...objects, ...others.flatMap((p) => p.objects)].map((o) => o.resource_id).filter(Boolean));
  const waiting = (outlet.resources ?? []).filter((r) => !placed.has(r.id));
  const current = selected === null ? null : objects[selected];

  const inside = (o: PlanObject): PlanObject => {
    const w = clamp(Math.round(o.w), 4, size.width);
    const h = clamp(Math.round(o.h), 4, size.height);
    return { ...o, w, h, x: clamp(Math.round(o.x), 0, size.width - w), y: clamp(Math.round(o.y), 0, size.height - h), rotation: ((Math.round(o.rotation) % 360) + 360) % 360 };
  };
  const change = (i: number, patch: Partial<PlanObject>) => setObjects((all) => all.map((o, j) => (j === i ? inside({ ...o, ...patch }) : o)));
  const add = (o: PlanObject) => {
    // Areas go underneath, so the tables on them can still be picked up.
    setObjects(o.kind === "zone" ? [inside(o), ...objects] : [...objects, inside(o)]);
    setSelected(o.kind === "zone" ? 0 : objects.length);
  };
  const tableAt = (r: NonNullable<Outlet["resources"]>[number], n: number): PlanObject => {
    const side = 70 + Math.min(r.max_capacity, 10) * 6;
    const perRow = Math.max(1, Math.floor((size.width - 40) / 150));
    return { kind: "table", shape: r.max_capacity <= 4 ? "circle" : "rect", x: 40 + (n % perRow) * 150, y: 40 + Math.floor(n / perRow) * 150, w: r.max_capacity > 6 ? side + 40 : side, h: side, rotation: 0, label: null, resource_id: r.id };
  };
  const nextNumber = String(Math.max(0, ...(outlet.resources ?? []).map((r) => Number(/\d+$/.exec(r.label)?.[0] ?? 0))) + 1);
  const create = useAction(
    () =>
      ok(
        api.POST("/api/v1/outlets/{outlet_id}/resources", {
          params: { path: { outlet_id: outlet.id } },
          body: { kind: "table", label: fresh.label.trim() || nextNumber, max_capacity: Number(fresh.seats) || 1 },
        }),
      ),
    {
      success: (r) => `Table ${r.label} added.`,
      onDone: (r) => {
        setFresh({ ...fresh, label: "" });
        add(tableAt(r, objects.filter((o) => o.kind === "table").length));
      },
    },
  );
  const point = (e: PointerEvent) => {
    const m = svg.current?.getScreenCTM();
    if (!m) return { x: 0, y: 0 };
    return new DOMPoint(e.clientX, e.clientY).matrixTransform(m.inverse());
  };
  const onGrab = (i: number, e: PointerEvent<SVGGElement>) => {
    const o = objects[i];
    if (!o) return;
    const p = point(e);
    drag.current = { index: i, dx: p.x - o.x, dy: p.y - o.y };
    svg.current?.setPointerCapture(e.pointerId);
    setSelected(i);
  };
  const onMove = (e: PointerEvent<SVGSVGElement>) => {
    const d = drag.current;
    if (!d) return;
    const p = point(e);
    change(d.index, { x: snap(p.x - d.dx), y: snap(p.y - d.dy) });
  };
  const removeAt = (i: number) => {
    setObjects(objects.filter((_, j) => j !== i));
    setSelected(null);
  };
  const onKey = (i: number, e: KeyboardEvent<SVGGElement>) => {
    const o = objects[i];
    const step = { ArrowLeft: [-GRID, 0], ArrowRight: [GRID, 0], ArrowUp: [0, -GRID], ArrowDown: [0, GRID] }[e.key];
    if (o && step) {
      e.preventDefault();
      setSelected(i);
      change(i, { x: o.x + (step[0] ?? 0), y: o.y + (step[1] ?? 0) });
    } else if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      setSelected(i);
    } else if (e.key === "Delete" || e.key === "Backspace") {
      e.preventDefault();
      removeAt(i);
    }
  };
  const resize = (patch: Partial<typeof size>) => {
    const next = { ...size, ...patch };
    setSize(next);
  };
  const save = useAction(
    () => {
      const body: components["schemas"]["FloorPlanIn"] = {
        name: name.trim(),
        level,
        ...size,
        objects: objects.map((o) => ({ ...inside(o), kind: o.kind as Kind, shape: o.shape === "circle" ? "circle" : "rect", label: o.kind === "table" ? null : o.label || null, resource_id: o.resource_id ?? null })),
        base_version: plan?.number ?? null,
      };
      return plan
        ? ok(api.PUT("/api/v1/outlets/{outlet_id}/floor-plans/{plan_id}", { params: { path: { outlet_id: outlet.id, plan_id: plan.id } }, body }))
        : ok(api.POST("/api/v1/outlets/{outlet_id}/floor-plans", { params: { path: { outlet_id: outlet.id } }, body }));
    },
    { success: (p) => `${p.name} saved (version ${p.number}).`, onDone: onClose },
  );
  const remove = useAction(
    () => ok(api.DELETE("/api/v1/outlets/{outlet_id}/floor-plans/{plan_id}", { params: { path: { outlet_id: outlet.id, plan_id: plan?.id ?? "" } } })),
    { success: "Floor plan removed. Its tables and reservations are unchanged.", onDone: onClose },
  );
  const number = (text: string, key: "x" | "y" | "w" | "h" | "rotation") =>
    current && selected !== null ? (
      <Field label={text}>{(p) => <Input {...p} type="number" value={current[key]} onChange={(e) => change(selected, { [key]: Number(e.target.value) || 0 })} />}</Field>
    ) : null;
  return (
    <Dialog
      open
      size="lg"
      title={plan ? `Edit ${plan.name}` : "Draw a floor plan"}
      description="Drag things into place, or select one and use the arrow keys. Delete removes it."
      onClose={onClose}
      footer={
        <>
          {plan ? <Button variant="danger" className="mr-auto" disabled={remove.isPending} onClick={() => remove.mutate(undefined)}>Remove plan</Button> : null}
          <Button variant="secondary" onClick={onClose}>Close</Button>
          <Button disabled={save.isPending || name.trim().length < 2} onClick={() => save.mutate(undefined)}>Save plan</Button>
        </>
      }
    >
      <div className="grid gap-4">
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <Field label="Level">
            {(p) => (
              <Select {...p} value={level} onChange={(e) => setLevel(Number(e.target.value))}>
                {LEVELS.map((l) => (
                  <option key={l.value} value={l.value}>{l.text}</option>
                ))}
              </Select>
            )}
          </Field>
          <Field label="Name">{(p) => <Input {...p} required minLength={2} maxLength={60} placeholder="Terrace" value={name} onChange={(e) => setName(e.target.value)} />}</Field>
          <Field label="Width">{(p) => <Input {...p} type="number" min={200} max={5000} step={50} value={size.width} onChange={(e) => resize({ width: clamp(Number(e.target.value) || 200, 200, 5000) })} />}</Field>
          <Field label="Height">{(p) => <Input {...p} type="number" min={200} max={5000} step={50} value={size.height} onChange={(e) => resize({ height: clamp(Number(e.target.value) || 200, 200, 5000) })} />}</Field>
        </div>
        <div className="flex flex-wrap items-end gap-2 text-sm">
          <Field label="New table number">{(p) => <Input {...p} className="w-28" maxLength={40} placeholder={nextNumber} value={fresh.label} onChange={(e) => setFresh({ ...fresh, label: e.target.value })} />}</Field>
          <Field label="Seats">{(p) => <Input {...p} className="w-20" type="number" min={1} max={1000} value={fresh.seats} onChange={(e) => setFresh({ ...fresh, seats: e.target.value })} />}</Field>
          <Button disabled={create.isPending} onClick={() => create.mutate(undefined)}>Add table</Button>
        </div>
        <div className="flex flex-wrap items-center gap-1.5 text-sm">
          {waiting.length ? (
            <>
              <span className="text-muted">Not placed yet:</span>
              {waiting.map((r) => (
                <Button key={r.id} size="sm" variant="secondary" onClick={() => add(tableAt(r, objects.filter((o) => o.kind === "table").length))}>+ {r.label}</Button>
              ))}
              {waiting.length > 1 ? (
                <Button size="sm" onClick={() => { const n = objects.filter((o) => o.kind === "table").length; setObjects([...objects, ...waiting.map((r, i) => inside(tableAt(r, n + i)))]); }}>Place all</Button>
              ) : null}
            </>
          ) : (
            <span className="text-muted">{outlet.resources?.length ? "Every table is on a plan." : "No tables yet: add the first one above."}</span>
          )}
        </div>
        <div className="flex flex-wrap gap-1.5">
          {THINGS.map((t) => (
            <Button key={t.kind} size="sm" variant="secondary" onClick={() => add({ kind: t.kind, shape: t.kind === "plant" ? "circle" : "rect", x: 40, y: 40, w: t.w, h: t.h, rotation: 0, label: t.label ?? null, resource_id: null })}>+ {t.text}</Button>
          ))}
        </div>
        <FloorPlanDrawing ref={svg} {...size} objects={objects} title="Floor plan editor" tables={labels(outlet)} editing={{ selected, onGrab, onKey }} onPointerMove={onMove} onPointerUp={() => (drag.current = null)} />
        {current && selected !== null ? (
          <div className="grid grid-cols-3 gap-3 rounded-lg border border-line p-3 sm:grid-cols-4">
            {current.kind === "table" && current.resource_id ? <TableDetails key={current.resource_id} outlet={outlet} id={current.resource_id} /> : null}
            {current.kind === "table" ? (
              <Field label="Shape">
                {(p) => (
                  <Select {...p} value={current.shape} onChange={(e) => change(selected, { shape: e.target.value })}>
                    <option value="circle">Round</option>
                    <option value="rect">Square or long</option>
                  </Select>
                )}
              </Field>
            ) : (
              <Field label="Text">{(p) => <Input {...p} maxLength={40} value={current.label ?? ""} onChange={(e) => change(selected, { label: e.target.value })} />}</Field>
            )}
            {number("Left", "x")}
            {number("Top", "y")}
            {number("Width", "w")}
            {number("Height", "h")}
            {number("Turn (°)", "rotation")}
            <Button variant="secondary" className="self-end" onClick={() => removeAt(selected)}>Take off plan</Button>
          </div>
        ) : null}
        <ErrorNotice error={save.error ?? remove.error ?? create.error} />
      </div>
    </Dialog>
  );
}

/** The selected table's number and seats. These belong to the table itself, so they are saved at
 * once and change everywhere: the book, the live floor and what guests see. */
function TableDetails({ outlet, id }: { outlet: Outlet; id: string }) {
  const { api } = useSession();
  const table = outlet.resources?.find((r) => r.id === id);
  const [label, setLabel] = useState(table?.label ?? "");
  const [seats, setSeats] = useState(String(table?.max_capacity ?? 2));
  const save = useAction(
    () =>
      ok(
        api.PUT("/api/v1/outlets/{outlet_id}/resources/{resource_id}", {
          params: { path: { outlet_id: outlet.id, resource_id: id } },
          body: {
            kind: table?.kind as components["schemas"]["ResourceIn"]["kind"],
            label: label.trim(),
            min_capacity: Math.min(table?.min_capacity ?? 1, Number(seats) || 1),
            max_capacity: Number(seats) || 1,
          },
        }),
      ),
    { success: (r) => `Table ${r.label}: ${r.max_capacity} seats.` },
  );
  if (!table) return null;
  const changed = label.trim() !== table.label || Number(seats) !== table.max_capacity;
  return (
    <>
      <Field label="Table number">{(p) => <Input {...p} maxLength={40} value={label} onChange={(e) => setLabel(e.target.value)} />}</Field>
      <Field label="Seats">{(p) => <Input {...p} type="number" min={1} max={1000} value={seats} onChange={(e) => setSeats(e.target.value)} />}</Field>
      <Button variant="secondary" className="self-end" disabled={!changed || !label.trim() || save.isPending} onClick={() => save.mutate(undefined)}>Update table</Button>
      <ErrorNotice error={save.error} className="col-span-full" />
    </>
  );
}
