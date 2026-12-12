"use client";

import { type components, formatMoney, ok, parseAmount } from "@diyneco/api-client";
import {
  Badge,
  Button,
  Card,
  CardHeader,
  Dialog,
  EmptyState,
  ErrorNotice,
  Field,
  Input,
  PageHeader,
  Select,
  Skeleton,
  Table,
  Td,
  Th,
} from "@diyneco/shared-ui";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { isoDay, useAction } from "../common";
import { useSession } from "../session";

// Rates and availability (D103). Every figure comes from the server: free rooms per night are
// rooms minus stays minus rooms out of order; the rate is the night's highest-priority period or
// the base rate. Closures and out-of-order rooms change what can be sold at once.

type Night = components["schemas"]["CalendarNight"];
type RoomTypeRow = components["schemas"]["CalendarRoomType"];
type Period = components["schemas"]["PeriodOut"];
const DAYS = 14;
const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

function addDays(iso: string, n: number): string {
  const [y, m, d] = iso.split("-").map(Number);
  const t = new Date(Date.UTC(y ?? 2000, (m ?? 1) - 1, (d ?? 1) + n));
  return t.toISOString().slice(0, 10);
}

export function Calendar() {
  const { api, can } = useSession();
  const [start, setStart] = useState(isoDay(0));
  const end = addDays(start, DAYS - 1);
  const manage = can("rooms.manage");
  const cal = useQuery({
    queryKey: ["availability", start],
    queryFn: () => ok(api.GET("/api/v1/availability", { params: { query: { from: start, to: end } } })),
  });
  const [cell, setCell] = useState<{ type: RoomTypeRow; night: Night } | null>(null);
  const [adding, setAdding] = useState(false);
  const days = cal.data?.room_types[0]?.nights.map((n) => n.date) ?? [];

  return (
    <>
      <PageHeader
        title="Rates & availability"
        description="Free rooms and the night's rate for each room type. Select a night to close it or take a room out of order."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Button variant="secondary" onClick={() => setStart(addDays(start, -DAYS))} aria-label="Earlier">
              ←
            </Button>
            <Input type="date" aria-label="From" value={start} onChange={(e) => e.target.value && setStart(e.target.value)} className="w-auto" />
            <Button variant="secondary" onClick={() => setStart(addDays(start, DAYS))} aria-label="Later">
              →
            </Button>
            {manage ? <Button onClick={() => setAdding(true)}>Add rate or rule</Button> : null}
          </div>
        }
      />
      <ErrorNotice error={cal.error} />
      {cal.isLoading ? <Skeleton className="h-64" /> : null}
      {cal.data && cal.data.room_types.length === 0 ? (
        <EmptyState title="No room types yet" body="Add room types and rooms under Rooms first." />
      ) : null}
      {cal.data && cal.data.room_types.length ? (
        <Card className="overflow-x-auto">
          <table className="w-full border-collapse text-xs">
            <thead>
              <tr>
                <th className="sticky left-0 z-10 bg-surface px-3 py-2 text-left">Room type</th>
                {days.map((iso) => {
                  const dt = new Date(`${iso}T00:00:00Z`);
                  const wd = WEEKDAYS[(dt.getUTCDay() + 6) % 7];
                  return (
                    <th key={iso} className={`px-2 py-2 text-center font-medium ${wd === "Sat" || wd === "Sun" ? "bg-surface-2" : ""}`}>
                      <div>{wd}</div>
                      <div className="tabular-nums text-muted">{iso.slice(8)}</div>
                    </th>
                  );
                })}
              </tr>
            </thead>
            <tbody>
              {cal.data.room_types.map((t) => (
                <tr key={t.id} className="border-t border-line">
                  <th scope="row" className="sticky left-0 z-10 bg-surface px-3 py-2 text-left font-medium">
                    {t.name} {t.listed ? <Badge tone="info">Marketplace</Badge> : null}
                  </th>
                  {t.nights.map((n) => (
                    <td key={n.date} className="p-0.5">
                      <button
                        type="button"
                        disabled={!manage}
                        onClick={() => setCell({ type: t, night: n })}
                        aria-label={`${t.name}, ${n.date}: ${n.closed ? "closed" : `${n.available} of ${n.rooms} free`}, ${formatMoney(n.rate)}`}
                        className={`w-full rounded px-1 py-1.5 text-center tabular-nums ${
                          n.closed ? "bg-crit/15 text-crit" : n.available === 0 ? "bg-warn/15" : "bg-good/10"
                        }`}
                      >
                        <div className="font-semibold">{n.closed ? "Closed" : `${n.available}/${n.rooms}`}</div>
                        <div className="text-muted">{formatMoney(n.rate)}</div>
                        {n.min_stay || n.closed_to_arrival ? (
                          <div className="text-[10px] text-muted">
                            {n.min_stay ? `min ${n.min_stay}` : ""}
                            {n.closed_to_arrival ? " no arr." : ""}
                          </div>
                        ) : null}
                      </button>
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      ) : null}
      {cal.data ? <Periods types={cal.data.room_types} currency={cal.data.currency} /> : null}
      <QuoteTester types={cal.data?.room_types ?? []} />
      {cell ? <NightDialog cell={cell} onClose={() => setCell(null)} /> : null}
      {adding && cal.data ? (
        <PeriodDialog types={cal.data.room_types} currency={cal.data.currency} onClose={() => setAdding(false)} />
      ) : null}
    </>
  );
}

function NightDialog({ cell, onClose }: { cell: { type: RoomTypeRow; night: Night }; onClose: () => void }) {
  const { api } = useSession();
  const { type, night } = cell;
  const rooms = useQuery({ queryKey: ["rooms"], queryFn: () => ok(api.GET("/api/v1/rooms")) });
  const ofType = (rooms.data?.data ?? []).filter((r) => r.room_type.id === type.id);
  const [roomId, setRoomId] = useState("");
  const [until, setUntil] = useState(night.date);
  const [reason, setReason] = useState("");
  const blocks = useQuery({
    queryKey: ["blocks", night.date],
    queryFn: () => ok(api.GET("/api/v1/inventory/blocks", { params: { query: { from: night.date, to: night.date } } })),
  });
  const add = useAction(
    (kind: "closure" | "maintenance") =>
      ok(
        api.POST("/api/v1/inventory/blocks", {
          body: {
            kind,
            room_type_id: kind === "closure" ? type.id : null,
            room_id: kind === "maintenance" ? roomId : null,
            starts_on: night.date,
            ends_on: until,
            reason: reason.trim() || null,
          },
        }),
      ),
    { success: (b) => (b.kind === "closure" ? "Closed for sale." : "Room taken out of order."), onDone: onClose },
  );
  const release = useAction(
    (id: string) => ok(api.DELETE("/api/v1/inventory/blocks/{block_id}", { params: { path: { block_id: id } } })),
    { success: "Released.", onDone: onClose },
  );
  const here = (blocks.data?.data ?? []).filter((b) => b.room_type_id === type.id || ofType.some((r) => r.id === b.room_id) || (!b.room_type_id && !b.room_id));
  return (
    <Dialog open title={`${type.name}, ${night.date}`} onClose={onClose}>
      <div className="grid gap-4 text-sm">
        <p>
          {night.rooms} rooms · {night.booked} booked · {night.blocked} out of order · <strong>{night.available} free</strong> ·{" "}
          {formatMoney(night.rate)}
          {night.period ? ` (${night.period})` : " (base rate)"}
        </p>
        {here.length ? (
          <ul className="grid gap-1">
            {here.map((b) => (
              <li key={b.id} className="flex items-center justify-between gap-2 rounded border border-line px-2 py-1">
                <span>
                  {b.kind === "closure" ? (b.room_type_id ? "Closed" : "Whole property closed") : `Room ${ofType.find((r) => r.id === b.room_id)?.number ?? ""} out of order`}{" "}
                  {b.starts_on} to {b.ends_on}
                  {b.reason ? `: ${b.reason}` : ""}
                </span>
                <Button size="sm" variant="ghost" onClick={() => release.mutate(b.id)}>
                  Release
                </Button>
              </li>
            ))}
          </ul>
        ) : null}
        <Field label="Until (last night)">
          {(p) => <Input {...p} type="date" min={night.date} value={until} onChange={(e) => setUntil(e.target.value)} />}
        </Field>
        <Field label="Reason (optional)">{(p) => <Input {...p} maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} />}</Field>
        <div className="flex flex-wrap gap-2">
          <Button variant="danger" onClick={() => add.mutate("closure")} disabled={add.isPending}>
            Close {type.name} for sale
          </Button>
        </div>
        <div className="flex flex-wrap items-end gap-2">
          <Field label="Room out of order">
            {(p) => (
              <Select {...p} value={roomId} onChange={(e) => setRoomId(e.target.value)}>
                <option value="">Choose a room</option>
                {ofType.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.number}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <Button variant="secondary" disabled={!roomId || add.isPending} onClick={() => add.mutate("maintenance")}>
            Take out of order
          </Button>
        </div>
        <ErrorNotice error={add.error ?? release.error} />
      </div>
    </Dialog>
  );
}

function Periods({ types, currency }: { types: RoomTypeRow[]; currency: string }) {
  const { api, can } = useSession();
  const periods = useQuery({ queryKey: ["rate-periods"], queryFn: () => ok(api.GET("/api/v1/rates/periods")) });
  const [editing, setEditing] = useState<Period | null>(null);
  const remove = useAction(
    (id: string) => ok(api.DELETE("/api/v1/rates/periods/{period_id}", { params: { path: { period_id: id } } })),
    { success: "Period removed." },
  );
  const rows = periods.data?.data ?? [];
  const typeName = (id: string | null) => (id ? (types.find((t) => t.id === id)?.name ?? "One room type") : "All room types");
  return (
    <Card className="mt-6">
      <CardHeader title="Seasons, weekend rates and stay rules" description="When periods overlap, the higher priority sets the rate; the strictest stay rule always applies." />
      <ErrorNotice error={remove.error} className="mx-5 mt-3" />
      {rows.length === 0 ? <p className="px-5 py-4 text-sm text-muted">No periods: every night uses the room type's base rate.</p> : null}
      {rows.length ? (
        <div className="overflow-x-auto">
          <Table>
            <thead>
              <tr>
                <Th>Name</Th>
                <Th>Applies to</Th>
                <Th>Nights</Th>
                <Th>Days</Th>
                <Th>Rate</Th>
                <Th>Rules</Th>
                <Th />
              </tr>
            </thead>
            <tbody>
              {rows.map((p) => (
                <tr key={p.id}>
                  <Td className="font-medium">{p.name}</Td>
                  <Td>{typeName(p.room_type_id)}</Td>
                  <Td className="tabular-nums">
                    {p.starts_on} to {p.ends_on}
                  </Td>
                  <Td>{p.weekdays === 127 ? "Every day" : WEEKDAYS.filter((_, i) => p.weekdays & (1 << i)).join(", ")}</Td>
                  <Td className="tabular-nums">
                    {p.rate ? formatMoney(p.rate) : p.adjust_bp != null ? `${p.adjust_bp > 0 ? "+" : ""}${p.adjust_bp / 100}%` : "—"}
                    {p.priority ? <span className="text-muted"> · priority {p.priority}</span> : null}
                  </Td>
                  <Td>
                    {[
                      p.min_stay ? `min ${p.min_stay}` : "",
                      p.max_stay ? `max ${p.max_stay}` : "",
                      p.closed_to_arrival ? "no arrivals" : "",
                      p.closed_to_departure ? "no departures" : "",
                    ]
                      .filter(Boolean)
                      .join(", ") || "—"}
                  </Td>
                  <Td className="whitespace-nowrap">
                    {can("rooms.manage") ? (
                      <>
                        <Button size="sm" variant="ghost" onClick={() => setEditing(p)}>
                          Edit
                        </Button>
                        <Button size="sm" variant="ghost" onClick={() => remove.mutate(p.id)}>
                          Remove
                        </Button>
                      </>
                    ) : null}
                  </Td>
                </tr>
              ))}
            </tbody>
          </Table>
        </div>
      ) : null}
      {editing ? <PeriodDialog types={types} currency={currency} period={editing} onClose={() => setEditing(null)} /> : null}
    </Card>
  );
}

function PeriodDialog({
  types,
  currency,
  period,
  onClose,
}: {
  types: RoomTypeRow[];
  currency: string;
  period?: Period;
  onClose: () => void;
}) {
  const { api } = useSession();
  const [f, setF] = useState({
    name: period?.name ?? "",
    room_type_id: period?.room_type_id ?? "",
    starts_on: period?.starts_on ?? isoDay(0),
    ends_on: period?.ends_on ?? isoDay(30),
    weekdays: period?.weekdays ?? 127,
    mode: period?.rate ? "rate" : period?.adjust_bp != null ? "adjust" : "none",
    rate: period?.rate ? String(period.rate.amount_minor / 100) : "",
    adjust: period?.adjust_bp != null ? String(period.adjust_bp / 100) : "",
    priority: String(period?.priority ?? 0),
    min_stay: period?.min_stay ? String(period.min_stay) : "",
    max_stay: period?.max_stay ? String(period.max_stay) : "",
    closed_to_arrival: period?.closed_to_arrival ?? false,
    closed_to_departure: period?.closed_to_departure ?? false,
  });
  const [problem, setProblem] = useState<string | null>(null);
  const save = useAction(
    () => {
      const minor = f.mode === "rate" ? parseAmount(f.rate, currency) : null;
      const body = {
        name: f.name.trim(),
        room_type_id: f.room_type_id || null,
        starts_on: f.starts_on,
        ends_on: f.ends_on,
        weekdays: f.weekdays,
        rate: minor != null ? { amount_minor: minor, currency } : null,
        adjust_bp: f.mode === "adjust" ? Math.round(Number(f.adjust) * 100) : null,
        priority: Number(f.priority) || 0,
        min_stay: f.min_stay ? Number(f.min_stay) : null,
        max_stay: f.max_stay ? Number(f.max_stay) : null,
        closed_to_arrival: f.closed_to_arrival,
        closed_to_departure: f.closed_to_departure,
      };
      return period
        ? ok(api.PUT("/api/v1/rates/periods/{period_id}", { params: { path: { period_id: period.id } }, body }))
        : ok(api.POST("/api/v1/rates/periods", { body }));
    },
    { success: "Saved. The calendar shows the new rates.", onDone: onClose },
  );
  const toggleDay = (i: number) => setF({ ...f, weekdays: f.weekdays ^ (1 << i) || f.weekdays });
  return (
    <Dialog open title={period ? `Edit ${period.name}` : "Add a rate or stay rule"} onClose={onClose}>
      <form
        className="grid gap-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (f.mode === "rate" && parseAmount(f.rate, currency) == null) {
            setProblem(`Enter the nightly rate in ${currency}.`);
            return;
          }
          setProblem(null);
          save.mutate(undefined);
        }}
      >
        <Field label="Name" hint="e.g. Festive season, Weekends, Long stays">
          {(p) => <Input {...p} required maxLength={80} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />}
        </Field>
        <Field label="Room type">
          {(p) => (
            <Select {...p} value={f.room_type_id} onChange={(e) => setF({ ...f, room_type_id: e.target.value })}>
              <option value="">All room types</option>
              {types.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.name}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="First night">{(p) => <Input {...p} type="date" required value={f.starts_on} onChange={(e) => setF({ ...f, starts_on: e.target.value })} />}</Field>
          <Field label="Last night">{(p) => <Input {...p} type="date" required value={f.ends_on} onChange={(e) => setF({ ...f, ends_on: e.target.value })} />}</Field>
        </div>
        <fieldset>
          <legend className="mb-1 text-sm font-medium">Nights of the week</legend>
          <div className="flex flex-wrap gap-2 text-sm">
            {WEEKDAYS.map((w, i) => (
              <label key={w} className="flex items-center gap-1">
                <input type="checkbox" checked={Boolean(f.weekdays & (1 << i))} onChange={() => toggleDay(i)} />
                {w}
              </label>
            ))}
          </div>
        </fieldset>
        <Field label="Price">
          {(p) => (
            <Select {...p} value={f.mode} onChange={(e) => setF({ ...f, mode: e.target.value })}>
              <option value="none">No price change (stay rules only)</option>
              <option value="rate">A fixed nightly rate</option>
              <option value="adjust">A percentage of the base rate</option>
            </Select>
          )}
        </Field>
        {f.mode === "rate" ? (
          <Field label={`Nightly rate (${currency})`}>{(p) => <Input {...p} inputMode="decimal" value={f.rate} onChange={(e) => setF({ ...f, rate: e.target.value })} />}</Field>
        ) : null}
        {f.mode === "adjust" ? (
          <Field label="Change in %" hint="25 for 25 % more, -10 for 10 % less">
            {(p) => <Input {...p} inputMode="decimal" value={f.adjust} onChange={(e) => setF({ ...f, adjust: e.target.value })} />}
          </Field>
        ) : null}
        <div className="grid grid-cols-3 gap-3">
          <Field label="Priority">{(p) => <Input {...p} type="number" min={0} max={100} value={f.priority} onChange={(e) => setF({ ...f, priority: e.target.value })} />}</Field>
          <Field label="Min nights">{(p) => <Input {...p} type="number" min={1} max={365} value={f.min_stay} onChange={(e) => setF({ ...f, min_stay: e.target.value })} />}</Field>
          <Field label="Max nights">{(p) => <Input {...p} type="number" min={1} max={365} value={f.max_stay} onChange={(e) => setF({ ...f, max_stay: e.target.value })} />}</Field>
        </div>
        <div className="flex flex-wrap gap-4 text-sm">
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={f.closed_to_arrival} onChange={(e) => setF({ ...f, closed_to_arrival: e.target.checked })} />
            No arrivals
          </label>
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={f.closed_to_departure} onChange={(e) => setF({ ...f, closed_to_departure: e.target.checked })} />
            No departures
          </label>
        </div>
        {problem ? <p className="text-sm text-crit">{problem}</p> : null}
        <ErrorNotice error={save.error} />
        <Button type="submit" disabled={save.isPending}>
          Save
        </Button>
      </form>
    </Dialog>
  );
}

function QuoteTester({ types }: { types: RoomTypeRow[] }) {
  const { api } = useSession();
  const [f, setF] = useState({ room_type_id: "", arrival: isoDay(1), departure: isoDay(3), adults: "2", children: "0" });
  const run = useAction(() =>
    ok(
      api.POST("/api/v1/pricing/quote", {
        body: {
          room_type_id: f.room_type_id || types[0]?.id || "",
          arrival: f.arrival,
          departure: f.departure,
          adults: Number(f.adults),
          children: Number(f.children),
        },
      }),
    ),
  );
  const q = run.data;
  if (!types.length) return null;
  return (
    <Card className="mt-6 mb-8">
      <CardHeader title="Price a stay" description="Exactly what the booking engine will charge, with VAT and any levies." />
      <form
        className="grid gap-3 px-5 py-4 md:grid-cols-6"
        onSubmit={(e) => {
          e.preventDefault();
          run.mutate(undefined);
        }}
      >
        <Field label="Room type" className="md:col-span-2">
          {(p) => (
            <Select {...p} value={f.room_type_id} onChange={(e) => setF({ ...f, room_type_id: e.target.value })}>
              {types.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.name}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label="Check-in">{(p) => <Input {...p} type="date" value={f.arrival} onChange={(e) => setF({ ...f, arrival: e.target.value })} />}</Field>
        <Field label="Check-out">{(p) => <Input {...p} type="date" value={f.departure} onChange={(e) => setF({ ...f, departure: e.target.value })} />}</Field>
        <Field label="Adults">{(p) => <Input {...p} type="number" min={1} max={20} value={f.adults} onChange={(e) => setF({ ...f, adults: e.target.value })} />}</Field>
        <Field label="Children">{(p) => <Input {...p} type="number" min={0} max={20} value={f.children} onChange={(e) => setF({ ...f, children: e.target.value })} />}</Field>
        <div className="md:col-span-6">
          <Button type="submit" variant="secondary" disabled={run.isPending}>
            Price it
          </Button>
        </div>
      </form>
      <ErrorNotice error={run.error} className="mx-5 mb-4" />
      {q ? (
        <div className="border-t border-line px-5 py-4 text-sm">
          {q.problems.length ? (
            <ul className="mb-3 list-disc pl-5 text-crit">
              {q.problems.map((p) => (
                <li key={p.code}>{p.message}</li>
              ))}
            </ul>
          ) : (
            <p className="mb-3 text-good">Bookable: {q.available} free on every night.</p>
          )}
          <ul className="grid gap-1 tabular-nums">
            {q.nights.map((n) => (
              <li key={n.date} className="flex justify-between">
                <span>
                  {n.date} {n.period ? <span className="text-muted">({n.period})</span> : null}
                </span>
                <span>{formatMoney(n.total)}</span>
              </li>
            ))}
            {q.charges.map((c) => (
              <li key={c.code} className="flex justify-between text-muted">
                <span>{c.name}</span>
                <span>{formatMoney(c.amount)}</span>
              </li>
            ))}
            <li className="flex justify-between border-t border-line pt-1 font-semibold">
              <span>Total (includes {formatMoney(q.vat)} VAT)</span>
              <span>{formatMoney(q.total)}</span>
            </li>
          </ul>
        </div>
      ) : null}
    </Card>
  );
}
