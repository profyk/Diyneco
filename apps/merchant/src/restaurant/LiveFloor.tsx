"use client";

import { type components, ok } from "@diyneco/api-client";
import { Badge, Button, Card, CardHeader, Dialog, EmptyState, ErrorNotice, Field, FloorPlanDrawing, Input, Select, Skeleton, type TableLook } from "@diyneco/shared-ui";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { useAction } from "../common";
import { useSession } from "../session";

// The host's live floor (D116): who is at each table now, who is next and who is waiting. A
// table stays occupied until staff mark the party as left; the server checks every seating.

type Outlet = components["schemas"]["OutletOut"];
type Floor = components["schemas"]["FloorOut"];
type FloorTable = components["schemas"]["FloorTable"];
type Waiting = components["schemas"]["WaitlistOut"];

const STATE: Record<FloorTable["state"], { text: string; tone: TableLook["tone"]; badge: "neutral" | "info" | "good" | "warn" | "crit" }> = {
  free: { text: "free", tone: "free", badge: "good" },
  held: { text: "held", tone: "soon", badge: "warn" },
  booked: { text: "due now", tone: "soon", badge: "warn" },
  arrived: { text: "arrived", tone: "soon", badge: "info" },
  seated: { text: "seated", tone: "busy", badge: "crit" },
  turnover: { text: "being cleared", tone: "soon", badge: "warn" },
  blocked: { text: "out of service", tone: "busy", badge: "neutral" },
};

export function LiveFloor({ outlets }: { outlets: Outlet[] }) {
  const { api, can } = useSession();
  const [outletId, setOutletId] = useState(outlets[0]?.id ?? "");
  const [planId, setPlanId] = useState<string | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [seating, setSeating] = useState<{ table?: FloorTable; entry?: Waiting } | null>(null);
  const outlet = outlets.find((o) => o.id === outletId) ?? outlets[0];
  const q = useQuery({
    queryKey: ["floor", outlet?.id],
    enabled: Boolean(outlet),
    refetchInterval: 15_000,
    queryFn: () => ok(api.GET("/api/v1/outlets/{outlet_id}/floor", { params: { path: { outlet_id: outlet?.id ?? "" } } })),
  });
  const floor = q.data;
  const plan = floor?.plans.find((p) => p.id === planId) ?? floor?.plans[0];
  const drawn = new Set(floor?.plans.flatMap((p) => p.objects.map((o) => o.resource_id)) ?? []);
  const loose = floor?.tables.filter((t) => !drawn.has(t.id)) ?? [];
  const table = floor?.tables.find((t) => t.id === open);
  const manage = can("reservations.manage");
  const guests = floor?.tables.filter((t) => t.state === "seated").length ?? 0;
  return (
    <>
      <div className="mb-4 flex flex-wrap items-end gap-3">
        <Field label="Outlet">
          {(p) => (
            <Select {...p} value={outlet?.id} onChange={(e) => { setOutletId(e.target.value); setPlanId(null); }}>
              {outlets.map((o) => (
                <option key={o.id} value={o.id}>{o.name}</option>
              ))}
            </Select>
          )}
        </Field>
        {(floor?.plans.length ?? 0) > 1 ? (
          <div className="flex gap-1.5" role="group" aria-label="Area">
            {floor?.plans.map((p) => (
              <Button key={p.id} variant={p.id === plan?.id ? "primary" : "secondary"} aria-pressed={p.id === plan?.id} onClick={() => setPlanId(p.id)}>{p.name}{p.level_name === "Ground floor" ? "" : ` · ${p.level_name}`}</Button>
            ))}
          </div>
        ) : null}
        <p className="pb-2 text-sm text-muted">
          {guests} of {floor?.tables.length ?? 0} tables seated · {floor?.waitlist.length ?? 0} waiting
        </p>
        {manage ? <Button className="ml-auto" onClick={() => setSeating({})}>Seat a walk-in</Button> : null}
      </div>
      <ErrorNotice error={q.error} />
      {q.isLoading ? <Skeleton className="h-80" /> : null}
      {floor && floor.tables.length === 0 ? <EmptyState title="No tables yet" body="A manager adds tables in Set-up, then draws them on the floor plan." /> : null}
      {floor && floor.tables.length ? (
        <div className="grid gap-4 lg:grid-cols-[1fr_320px]">
          <div className="grid h-fit gap-3">
            {plan ? (
              <FloorPlanDrawing width={plan.width} height={plan.height} objects={plan.objects} title={`${plan.name}: live floor`} tables={looks(floor)} onTable={setOpen} />
            ) : null}
            {loose.length ? (
              <div>
                {plan ? <p className="mb-2 text-sm text-muted">Not on a floor plan</p> : null}
                <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
                  {loose.map((t) => (
                    <button key={t.id} type="button" onClick={() => setOpen(t.id)} className="rounded-card border border-line bg-surface p-3 text-left text-sm">
                      <span className="font-semibold">{t.label}</span> <span className="text-muted">· {t.max_capacity}</span>
                      <span className="mt-1 block"><Badge tone={STATE[t.state].badge}>{STATE[t.state].text}</Badge></span>
                    </button>
                  ))}
                </div>
              </div>
            ) : null}
          </div>
          <Waitlist outletId={floor.outlet_id} entries={floor.waitlist} manage={manage} onSeat={(entry) => setSeating({ entry })} />
        </div>
      ) : null}
      {table ? <TableDialog table={table} manage={manage} onClose={() => setOpen(null)} onSeat={() => { setOpen(null); setSeating({ table }); }} /> : null}
      {seating && floor ? <SeatDialog floor={floor} start={seating} onClose={() => setSeating(null)} /> : null}
    </>
  );
}

function looks(floor: Floor): Record<string, TableLook> {
  return Object.fromEntries(
    floor.tables.map((t) => {
      const s = STATE[t.state];
      const who = t.current ? `${t.current.guest_name.split(" ")[0]} · ${t.current.party_size}` : t.next ? `next ${t.next.local_time}` : `${t.max_capacity} seats`;
      return [t.id, { label: t.label, sub: who, tone: s.tone, description: `${s.text}, ${who}` }];
    }),
  );
}

function TableDialog({ table, manage, onClose, onSeat }: { table: FloorTable; manage: boolean; onClose: () => void; onSeat: () => void }) {
  const { api } = useSession();
  const act = useAction(
    ({ id, action }: { id: string; action: string }) =>
      ok(api.POST("/api/v1/reservations/{reservation_id}/{action}", { params: { path: { reservation_id: id, action } }, body: { reason: null } })),
    { success: (r) => `${r.guest_name}: ${r.status.replace("_", " ")}.`, onDone: onClose },
  );
  const party = table.current;
  const s = STATE[table.state];
  const button = (id: string, action: string, text: string) => (
    <Button disabled={act.isPending} onClick={() => act.mutate({ id, action })}>{text}</Button>
  );
  return (
    <Dialog open title={`${table.label} · ${table.max_capacity} seats`} description={table.zone ?? undefined} onClose={onClose} size="sm">
      <div className="grid gap-4 text-sm">
        <p><Badge tone={s.badge}>{s.text}</Badge>{table.block_reason ? <span className="ml-2 text-muted">{table.block_reason}</span> : null}</p>
        {party ? (
          <div>
            <p className="font-semibold">{party.guest_name}, party of {party.party_size}</p>
            <p className="text-muted">From {party.local_time} · {party.reference}</p>
          </div>
        ) : null}
        {table.next ? <p className="text-muted">Next: {table.next.guest_name}, {table.next.party_size} at {table.next.local_time}</p> : null}
        <ErrorNotice error={act.error} />
        {manage ? (
          <div className="flex flex-wrap gap-2">
            {party?.status === "confirmed" ? button(party.id, "arrive", "Arrived") : null}
            {party && ["confirmed", "arrived"].includes(party.status) ? button(party.id, "seat", "Seat") : null}
            {party?.status === "seated" ? button(party.id, "complete", "They have left") : null}
            {table.state === "free" ? <Button onClick={onSeat}>Seat a party here</Button> : null}
            {table.state === "turnover" ? <Button onClick={onSeat}>Ready: seat a party</Button> : null}
          </div>
        ) : null}
      </div>
    </Dialog>
  );
}

function SeatDialog({ floor, start, onClose }: { floor: Floor; start: { table?: FloorTable; entry?: Waiting }; onClose: () => void }) {
  const { api } = useSession();
  const [entryId, setEntryId] = useState(start.entry?.id ?? "");
  const entry = floor.waitlist.find((w) => w.id === entryId);
  const [party, setParty] = useState(String(start.entry?.party_size ?? 2));
  const [name, setName] = useState("");
  const [tableId, setTableId] = useState(start.table?.id ?? "");
  const [minutes, setMinutes] = useState("");
  const seat = useAction(
    () =>
      ok(
        api.POST("/api/v1/outlets/{outlet_id}/walk-ins", {
          params: { path: { outlet_id: floor.outlet_id } },
          body: { party_size: Number(party), guest_name: name.trim() || null, resource_ids: tableId ? [tableId] : null, duration_minutes: minutes ? Number(minutes) : null, waitlist_entry_id: entryId || null },
        }),
      ),
    { success: (r) => `${r.guest_name} seated at ${r.resources.map((x) => x.label).join(" + ")}.`, onDone: onClose },
  );
  const open = floor.tables.filter((t) => (t.state === "free" || t.state === "turnover") && t.max_capacity >= (Number(party) || 1));
  return (
    <Dialog open title="Seat a party now" onClose={onClose}>
      <form className="grid gap-4 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); seat.mutate(undefined); }}>
        {floor.waitlist.length ? (
          <Field label="From the waitlist" className="sm:col-span-2">
            {(p) => (
              <Select {...p} value={entryId} onChange={(e) => { setEntryId(e.target.value); const w = floor.waitlist.find((x) => x.id === e.target.value); if (w) setParty(String(w.party_size)); }}>
                <option value="">Someone new</option>
                {floor.waitlist.map((w) => <option key={w.id} value={w.id}>{w.guest_name} · {w.party_size}</option>)}
              </Select>
            )}
          </Field>
        ) : null}
        <Field label="Guests">{(p) => <Input {...p} type="number" min={1} max={1000} required value={party} onChange={(e) => setParty(e.target.value)} />}</Field>
        {entry ? null : <Field label="Name (optional)">{(p) => <Input {...p} minLength={2} maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />}</Field>}
        <Field label="Table">
          {(p) => (
            <Select {...p} value={tableId} onChange={(e) => setTableId(e.target.value)}>
              <option value="">Smallest that fits</option>
              {open.map((t) => <option key={t.id} value={t.id}>{t.label} · {t.max_capacity} seats{t.next ? ` · next ${t.next.local_time}` : ""}</option>)}
            </Select>
          )}
        </Field>
        <Field label="Visit length (min)" hint="Leave empty for the usual length">{(p) => <Input {...p} type="number" min={15} max={1440} value={minutes} onChange={(e) => setMinutes(e.target.value)} />}</Field>
        <ErrorNotice error={seat.error} className="sm:col-span-2" />
        <Button type="submit" className="sm:col-span-2" disabled={seat.isPending}>Seat now</Button>
      </form>
    </Dialog>
  );
}

function Waitlist({ outletId, entries, manage, onSeat }: { outletId: string; entries: Waiting[]; manage: boolean; onSeat: (e: Waiting) => void }) {
  const { api } = useSession();
  const [f, setF] = useState({ name: "", party: "2", phone: "", quote: "" });
  const add = useAction(
    () =>
      ok(
        api.POST("/api/v1/outlets/{outlet_id}/waitlist", {
          params: { path: { outlet_id: outletId } },
          body: { guest_name: f.name.trim(), party_size: Number(f.party), guest_phone: f.phone.trim() || null, quoted_minutes: f.quote ? Number(f.quote) : null },
        }),
      ),
    { success: (w) => `${w.guest_name} is on the waitlist.`, onDone: () => setF({ name: "", party: "2", phone: "", quote: "" }) },
  );
  const act = useAction(({ id, action }: { id: string; action: string }) => ok(api.POST("/api/v1/waitlist/{entry_id}/{action}", { params: { path: { entry_id: id, action } } })));
  return (
    <Card className="h-fit">
      <CardHeader title="Waitlist" description="Longest wait first" />
      <div className="grid gap-4 px-5 pb-5 text-sm">
        {entries.length === 0 ? <p className="text-muted">Nobody is waiting.</p> : null}
        <ul className="grid gap-3">
          {entries.map((w) => (
            <li key={w.id} className="border-b border-line pb-3">
              <p className="font-semibold">{w.guest_name} · {w.party_size}</p>
              <p className={w.quoted_minutes != null && w.waited_minutes > w.quoted_minutes ? "text-crit" : "text-muted"}>
                Waited {w.waited_minutes} min{w.quoted_minutes != null ? ` of ${w.quoted_minutes} quoted` : ""}{w.guest_phone ? ` · ${w.guest_phone}` : ""}{w.status === "notified" ? " · called" : ""}
              </p>
              {manage ? (
                <div className="mt-2 flex flex-wrap gap-1">
                  <Button size="sm" onClick={() => onSeat(w)}>Seat</Button>
                  {w.status === "waiting" ? <Button size="sm" variant="secondary" disabled={act.isPending} onClick={() => act.mutate({ id: w.id, action: "notify" })}>Mark called</Button> : null}
                  <Button size="sm" variant="secondary" disabled={act.isPending} onClick={() => act.mutate({ id: w.id, action: "leave" })}>Left</Button>
                </div>
              ) : null}
            </li>
          ))}
        </ul>
        <ErrorNotice error={act.error ?? add.error} />
        {manage ? (
          <form className="grid grid-cols-2 gap-2" onSubmit={(e) => { e.preventDefault(); add.mutate(undefined); }}>
            <Input aria-label="Guest name" placeholder="Name" required minLength={2} maxLength={120} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
            <Input aria-label="Guests" type="number" min={1} max={1000} required value={f.party} onChange={(e) => setF({ ...f, party: e.target.value })} />
            <Input aria-label="Phone" type="tel" placeholder="+27…" value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} />
            <Input aria-label="Quoted wait in minutes" type="number" min={0} max={600} placeholder="Wait (min)" value={f.quote} onChange={(e) => setF({ ...f, quote: e.target.value })} />
            <Button type="submit" variant="secondary" className="col-span-2" disabled={add.isPending}>Add to waitlist</Button>
          </form>
        ) : null}
      </div>
    </Card>
  );
}
