"use client";

import { type components, ok } from "@diyneco/api-client";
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
  Textarea,
  Th,
} from "@diyneco/shared-ui";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { isoDay, useAction } from "../common";
import { useSession } from "../session";
import { TableCodes } from "./TableCodes";
import { LiveFloor } from "./LiveFloor";
import { FloorPlans } from "./FloorDesigner";

// Reservations (D115): tables, venues and spa rooms on one engine. The book shows the day's
// parties with the host's actions; set-up holds outlets, opening hours, tables and rules. The
// server picks or checks every table, so two parties can never hold one at the same time.

type Outlet = components["schemas"]["OutletOut"];
type Reservation = components["schemas"]["ReservationOut"];
type Status = Reservation["status"];

const TONES: Record<Status, "neutral" | "info" | "good" | "warn" | "crit"> = {
  held: "warn",
  pending_approval: "warn",
  confirmed: "info",
  arrived: "good",
  seated: "good",
  completed: "neutral",
  cancelled: "crit",
  declined: "crit",
  no_show: "crit",
  expired: "neutral",
};
const NEXT: Partial<Record<Status, { action: string; label: string }[]>> = {
  pending_approval: [
    { action: "confirm", label: "Accept" },
    { action: "decline", label: "Decline" },
  ],
  held: [{ action: "confirm", label: "Confirm" }],
  confirmed: [
    { action: "arrive", label: "Arrived" },
    { action: "seat", label: "Seat" },
    { action: "no-show", label: "No-show" },
    { action: "cancel", label: "Cancel" },
  ],
  arrived: [{ action: "seat", label: "Seat" }],
  seated: [{ action: "complete", label: "Left" }],
};
const NEEDS_REASON = new Set(["cancel", "decline"]);
const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
type Kind = components["schemas"]["OutletIn"]["kind"];
const KINDS: Kind[] = ["restaurant", "bar", "venue", "spa", "activity", "coworking"];

export function Reservations() {
  const { api, can } = useSession();
  const [tab, setTab] = useState<"book" | "floor" | "setup">("book");
  const outlets = useQuery({ queryKey: ["outlets"], queryFn: () => ok(api.GET("/api/v1/outlets")) });
  const list = outlets.data?.data ?? [];
  return (
    <>
      <PageHeader
        title="Reservations"
        description="Tables, venues and spa bookings from the marketplace, the phone and walk-ins. The server never gives one table to two parties at once."
        actions={
          <div className="flex gap-2">
            <Button variant={tab === "book" ? "primary" : "secondary"} onClick={() => setTab("book")}>
              Book
            </Button>
            <Button variant={tab === "floor" ? "primary" : "secondary"} onClick={() => setTab("floor")}>
              Floor
            </Button>
            {can("outlets.manage") ? (
              <Button variant={tab === "setup" ? "primary" : "secondary"} onClick={() => setTab("setup")}>
                Set-up
              </Button>
            ) : null}
          </div>
        }
      />
      <ErrorNotice error={outlets.error} />
      {outlets.isLoading ? <Skeleton className="h-48" /> : null}
      {!outlets.isLoading && tab !== "setup" && list.length === 0 ? (
        <EmptyState
          title="No restaurant or venue yet"
          body={can("outlets.manage") ? "Open Set-up to add a restaurant, its opening hours and its tables." : "A manager sets up restaurants and tables first."}
        />
      ) : null}
      {tab === "book" && list.length ? <Book outlets={list} /> : null}
      {tab === "floor" && list.length ? <LiveFloor outlets={list} /> : null}
      {tab === "setup" ? <Setup outlets={list} /> : null}
    </>
  );
}

function Book({ outlets }: { outlets: Outlet[] }) {
  const { api, can } = useSession();
  const [outletId, setOutletId] = useState(outlets[0]?.id ?? "");
  const [day, setDay] = useState(isoDay(0));
  const [creating, setCreating] = useState(false);
  const [acting, setActing] = useState<{ r: Reservation; action: string } | null>(null);
  const [moving, setMoving] = useState<Reservation | null>(null);
  const outlet = outlets.find((o) => o.id === outletId) ?? outlets[0];
  const book = useQuery({
    queryKey: ["reservations", outlet?.id, day],
    enabled: Boolean(outlet),
    refetchInterval: 30_000,
    queryFn: () => ok(api.GET("/api/v1/reservations", { params: { query: { outlet_id: outlet?.id, date: day } } })),
  });
  const run = useAction(
    ({ r, action, reason }: { r: Reservation; action: string; reason?: string }) =>
      ok(
        api.POST("/api/v1/reservations/{reservation_id}/{action}", {
          params: { path: { reservation_id: r.id, action } },
          body: { reason: reason || null },
        }),
      ),
    { success: (r) => `${r.reference}: ${r.status.replace("_", " ")}.` },
  );
  const rows = book.data?.data ?? [];
  const live = rows.filter((r) => !["cancelled", "declined", "no_show", "expired"].includes(r.status));
  return (
    <>
      <div className="mb-4 flex flex-wrap items-end gap-3">
        <Field label="Outlet">
          {(p) => (
            <Select {...p} value={outlet?.id} onChange={(e) => setOutletId(e.target.value)}>
              {outlets.map((o) => (
                <option key={o.id} value={o.id}>
                  {o.name}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label="Day">{(p) => <Input {...p} type="date" value={day} onChange={(e) => setDay(e.target.value)} />}</Field>
        <p className="pb-2 text-sm text-muted">
          {live.length} parties, {live.reduce((n, r) => n + r.party_size, 0)} guests
        </p>
        {can("reservations.manage") ? (
          <Button className="ml-auto" onClick={() => setCreating(true)}>
            New reservation
          </Button>
        ) : null}
      </div>
      {outlet ? <TableStatus outlet={outlet} rows={live} /> : null}
      <ErrorNotice error={book.error ?? run.error} />
      {book.isLoading ? <Skeleton className="h-40" /> : null}
      {!book.isLoading && rows.length === 0 ? <EmptyState title="Nothing booked this day" body="Reservations appear here the moment they are made." /> : null}
      {rows.length ? (
        <Card className="overflow-x-auto">
          <Table>
            <thead>
              <tr>
                <Th>Time</Th>
                <Th>Guest</Th>
                <Th>Party</Th>
                <Th>Table</Th>
                <Th>Status</Th>
                <Th>Actions</Th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id}>
                  <Td className="tabular-nums">
                    {r.local_time}
                    <div className="font-mono text-xs text-muted">{r.reference}</div>
                  </Td>
                  <Td>
                    {r.guest_name}
                    <div className="text-xs text-muted">
                      {[r.guest_phone, r.occasion, r.special_requests].filter(Boolean).join(" · ")}
                    </div>
                  </Td>
                  <Td>{r.party_size}</Td>
                  <Td>{r.resources.map((x) => x.label).join(" + ") || "—"}</Td>
                  <Td>
                    <Badge tone={TONES[r.status]}>{r.status.replace("_", " ")}</Badge>
                    <div className="text-xs text-muted">{r.channel.replace("_", "-")}</div>
                  </Td>
                  <Td>
                    {can("reservations.manage") ? (
                      <div className="flex flex-wrap gap-1">
                        {(NEXT[r.status] ?? []).map((n) => (
                          <Button
                            key={n.action}
                            size="sm"
                            variant={NEEDS_REASON.has(n.action) || n.action === "no-show" ? "secondary" : "primary"}
                            disabled={run.isPending}
                            onClick={() => (NEEDS_REASON.has(n.action) ? setActing({ r, action: n.action }) : run.mutate({ r, action: n.action }))}
                          >
                            {n.label}
                          </Button>
                        ))}
                        {["held", "pending_approval", "confirmed", "arrived", "seated"].includes(r.status) ? (
                          <Button size="sm" variant="secondary" onClick={() => setMoving(r)}>
                            Move
                          </Button>
                        ) : null}
                      </div>
                    ) : null}
                  </Td>
                </tr>
              ))}
            </tbody>
          </Table>
        </Card>
      ) : null}
      {creating && outlet ? <NewReservation outlet={outlet} day={day} onClose={() => setCreating(false)} /> : null}
      {acting ? (
        <ReasonDialog
          title={acting.action === "cancel" ? "Cancel reservation" : "Decline request"}
          onClose={() => setActing(null)}
          onSubmit={(reason) => run.mutate({ ...acting, reason }, { onSuccess: () => setActing(null) })}
        />
      ) : null}
      {moving && outlet ? <MoveDialog outlet={outlet} reservation={moving} onClose={() => setMoving(null)} /> : null}
    </>
  );
}

/** Each table with who is there now or next; never a substitute for the server's checks. */
function TableStatus({ outlet, rows }: { outlet: Outlet; rows: Reservation[] }) {
  const now = Date.now();
  return (
    <div className="mb-4 grid grid-cols-2 gap-2 sm:grid-cols-4 lg:grid-cols-6">
      {(outlet.resources ?? []).map((t) => {
        const here = rows
          .filter((r) => r.resources.some((x) => x.id === t.id))
          .sort((a, b) => a.starts_at.localeCompare(b.starts_at));
        const seated = here.find((r) => r.status === "seated" || r.status === "arrived");
        const next = here.find((r) => new Date(r.starts_at).getTime() >= now - 15 * 60_000 && r !== seated);
        return (
          <div key={t.id} className="rounded-card border border-line bg-surface p-3 text-sm">
            <p className="font-semibold">
              {t.label} <span className="font-normal text-muted">· {t.max_capacity} seats</span>
            </p>
            <p className={seated ? "text-good" : "text-muted"}>{seated ? `Occupied: ${seated.guest_name}` : t.online ? "Free now" : "Not online"}</p>
            {next ? <p className="text-xs text-muted">Next {next.local_time} · {next.party_size}</p> : null}
          </div>
        );
      })}
    </div>
  );
}

function NewReservation({ outlet, day, onClose }: { outlet: Outlet; day: string; onClose: () => void }) {
  const { api } = useSession();
  const [f, setF] = useState({ date: day, time: "", party: "2", table: "", name: "", phone: "", email: "", occasion: "", notes: "", channel: "phone" as "phone" | "walk_in" | "direct" });
  const slots = useQuery({
    queryKey: ["availability", outlet.id, f.date, f.party],
    queryFn: () =>
      ok(api.GET("/api/v1/outlets/{outlet_id}/availability", { params: { path: { outlet_id: outlet.id }, query: { date: f.date, party: Number(f.party) || 1 } } })),
  });
  const slot = slots.data?.slots.find((s) => s.time === f.time);
  const save = useAction(
    () =>
      ok(
        api.POST("/api/v1/reservations", {
          body: {
            outlet_id: outlet.id,
            date: f.date,
            time: f.time,
            party_size: Number(f.party),
            resource_ids: f.table ? [f.table] : null,
            guest_name: f.name.trim(),
            guest_phone: f.phone.trim() || null,
            guest_email: f.email.trim() || null,
            occasion: f.occasion.trim() || null,
            special_requests: f.notes.trim() || null,
            channel: f.channel,
          },
        }),
      ),
    { success: (r) => `Booked ${r.reference} at ${r.local_time}, ${r.resources.map((x) => x.label).join(" + ")}.`, onDone: onClose },
  );
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  return (
    <Dialog open title={`New reservation · ${outlet.name}`} onClose={onClose} size="lg">
      <form
        className="grid gap-4 sm:grid-cols-3"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate(undefined);
        }}
      >
        <Field label="Day">{(p) => <Input {...p} type="date" value={f.date} onChange={set("date")} />}</Field>
        <Field label="Party">{(p) => <Input {...p} type="number" min={1} max={1000} value={f.party} onChange={set("party")} />}</Field>
        <Field label="Taken by">
          {(p) => (
            <Select {...p} value={f.channel} onChange={(e) => setF({ ...f, channel: e.target.value as typeof f.channel })}>
              <option value="phone">Phone</option>
              <option value="walk_in">Walk-in</option>
              <option value="direct">Email or website</option>
            </Select>
          )}
        </Field>
        <div className="sm:col-span-3">
          <p className="mb-2 text-sm font-medium">Time</p>
          <ErrorNotice error={slots.error} />
          <div className="flex flex-wrap gap-1.5" role="radiogroup" aria-label="Time">
            {(slots.data?.slots ?? []).map((s) => (
              <button
                key={s.time}
                type="button"
                role="radio"
                aria-checked={f.time === s.time}
                disabled={!s.available}
                onClick={() => setF({ ...f, time: s.time, table: "" })}
                className={`rounded-full border px-3 py-1 text-sm tabular-nums disabled:opacity-40 ${f.time === s.time ? "border-blue bg-tint text-blue" : "border-line"}`}
              >
                {s.time}
              </button>
            ))}
            {slots.data && slots.data.slots.length === 0 ? <p className="text-sm text-muted">Closed this day. Staff can still book by typing a time below.</p> : null}
          </div>
          <Input className="mt-2 w-32" aria-label="Other time" placeholder="HH:MM" value={f.time} onChange={set("time")} pattern="[0-2][0-9]:[0-5][0-9]" />
        </div>
        <Field label="Table" className="sm:col-span-3" hint="Leave on automatic to give the party the smallest free table that seats them.">
          {(p) => (
            <Select {...p} value={f.table} onChange={set("table")}>
              <option value="">Automatic</option>
              {(slot?.resources ?? (outlet.resources ?? [])).map((t) => (
                <option key={t.id} value={t.id}>
                  {t.label} · {t.max_capacity} seats{"zone" in t && t.zone ? ` · ${t.zone}` : ""}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label="Guest name" className="sm:col-span-3">{(p) => <Input {...p} required minLength={2} maxLength={120} value={f.name} onChange={set("name")} />}</Field>
        <Field label="Phone" hint="e.g. +27821234567">{(p) => <Input {...p} type="tel" value={f.phone} onChange={set("phone")} />}</Field>
        <Field label="Email" hint="Gets the confirmation">{(p) => <Input {...p} type="email" value={f.email} onChange={set("email")} />}</Field>
        <Field label="Occasion">{(p) => <Input {...p} maxLength={60} value={f.occasion} onChange={set("occasion")} />}</Field>
        <Field label="Notes" className="sm:col-span-3">{(p) => <Textarea {...p} rows={2} maxLength={1000} value={f.notes} onChange={set("notes")} />}</Field>
        <ErrorNotice error={save.error} className="sm:col-span-3" />
        <Button type="submit" className="sm:col-span-3" disabled={!f.time || save.isPending}>
          Book {f.time ? `at ${f.time}` : ""}
        </Button>
      </form>
    </Dialog>
  );
}

function ReasonDialog({ title, onClose, onSubmit }: { title: string; onClose: () => void; onSubmit: (reason: string) => void }) {
  const [reason, setReason] = useState("");
  return (
    <Dialog open title={title} onClose={onClose}>
      <form
        className="grid gap-4"
        onSubmit={(e) => {
          e.preventDefault();
          onSubmit(reason.trim());
        }}
      >
        <Field label="Reason (sent to the guest)">{(p) => <Textarea {...p} required minLength={2} maxLength={1000} rows={3} value={reason} onChange={(e) => setReason(e.target.value)} />}</Field>
        <Button type="submit" variant="danger">
          {title}
        </Button>
      </form>
    </Dialog>
  );
}

function MoveDialog({ outlet, reservation, onClose }: { outlet: Outlet; reservation: Reservation; onClose: () => void }) {
  const { api } = useSession();
  const [picked, setPicked] = useState<string[]>(reservation.resources.map((x) => x.id));
  const move = useAction(
    () => ok(api.POST("/api/v1/reservations/{reservation_id}/move", { params: { path: { reservation_id: reservation.id } }, body: { resource_ids: picked } })),
    { success: (r) => `Moved to ${r.resources.map((x) => x.label).join(" + ")}.`, onDone: onClose },
  );
  const seats = (outlet.resources ?? []).filter((t) => picked.includes(t.id)).reduce((n, t) => n + t.max_capacity, 0);
  return (
    <Dialog open title={`Move ${reservation.guest_name} (${reservation.party_size})`} onClose={onClose}>
      <div className="grid gap-3 text-sm">
        <p className="text-muted">Choose one table, or several to join them. The server refuses a table that is taken during this visit.</p>
        <div className="grid grid-cols-2 gap-2">
          {(outlet.resources ?? []).map((t) => (
            <label key={t.id} className="flex items-center gap-2 rounded border border-line p-2">
              <input type="checkbox" checked={picked.includes(t.id)} onChange={(e) => setPicked(e.target.checked ? [...picked, t.id] : picked.filter((x) => x !== t.id))} />
              {t.label} · {t.max_capacity} seats
            </label>
          ))}
        </div>
        <p className={seats < reservation.party_size ? "text-crit" : "text-muted"}>{seats} seats chosen</p>
        <ErrorNotice error={move.error} />
        <Button disabled={!picked.length || seats < reservation.party_size || move.isPending} onClick={() => move.mutate(undefined)}>
          Move
        </Button>
      </div>
    </Dialog>
  );
}

// --- Set-up ------------------------------------------------------------------------------

type GuestOrders = NonNullable<components["schemas"]["OutletIn"]["guest_orders"]>;

function Setup({ outlets }: { outlets: Outlet[] }) {
  const [editing, setEditing] = useState<Outlet | "new" | null>(null);
  const [codes, setCodes] = useState<Outlet | null>(null);
  return (
    <div className="grid gap-4">
      <div className="flex justify-end">
        <Button onClick={() => setEditing("new")}>Add a restaurant or venue</Button>
      </div>
      {outlets.length === 0 ? <EmptyState title="Nothing set up yet" body="Add a restaurant, bar, venue or spa, then its tables or rooms." /> : null}
      {outlets.map((o) => (
        <Card key={o.id}>
          <CardHeader
            title={o.name}
            description={`${o.kind} · ${o.duration_minutes} min visits · ${o.min_party}–${o.max_party} guests online · ${o.published ? "on the marketplace" : "not published"}${o.requires_approval ? " · requests need approval" : ""}`}
            actions={
              <>
                {o.kind === "restaurant" || o.kind === "bar" ? (
                  <Button variant="secondary" onClick={() => setCodes(o)}>
                    Table QR codes
                  </Button>
                ) : null}
                <Button variant="secondary" onClick={() => setEditing(o)}>
                  Edit
                </Button>
              </>
            }
          />
          <div className="px-5 pb-5">
            <p className="mb-3 text-sm text-muted">
              {o.hours.length
                ? DAYS.map((d, i) => {
                    const h = o.hours.filter((x) => x.weekday === i);
                    return `${d} ${h.length ? h.map((x) => `${x.opens}–${x.closes}`).join(", ") : "closed"}`;
                  }).join(" · ")
                : "No opening hours: guests cannot book online yet."}
            </p>
            <Tables outlet={o} />
            <FloorPlans outlet={o} />
          </div>
        </Card>
      ))}
      {codes ? <TableCodes outlet={codes} onClose={() => setCodes(null)} /> : null}
      {editing ? <OutletDialog outlet={editing === "new" ? null : editing} onClose={() => setEditing(null)} /> : null}
    </div>
  );
}

function Tables({ outlet }: { outlet: Outlet }) {
  const { api } = useSession();
  const [f, setF] = useState({ label: "", min: "1", max: "4", zone: "", features: "" });
  const add = useAction(
    () =>
      ok(
        api.POST("/api/v1/outlets/{outlet_id}/resources", {
          params: { path: { outlet_id: outlet.id } },
          body: {
            kind: outlet.kind === "spa" ? "treatment_room" : outlet.kind === "venue" ? "room" : "table",
            label: f.label.trim(),
            min_capacity: Number(f.min) || 1,
            max_capacity: Number(f.max) || 1,
            zone: f.zone.trim() || null,
            features: f.features.split(",").map((x) => x.trim()).filter(Boolean),
          },
        }),
      ),
    { success: "Added.", onDone: () => setF({ ...f, label: "" }) },
  );
  const remove = useAction(
    (id: string) => ok(api.DELETE("/api/v1/outlets/{outlet_id}/resources/{resource_id}", { params: { path: { outlet_id: outlet.id, resource_id: id } } })),
    { success: "Removed." },
  );
  const toggle = useAction(
    (t: components["schemas"]["ResourceOut"]) =>
      ok(
        api.PUT("/api/v1/outlets/{outlet_id}/resources/{resource_id}", {
          params: { path: { outlet_id: outlet.id, resource_id: t.id } },
          body: { kind: t.kind as components["schemas"]["ResourceIn"]["kind"], label: t.label, max_capacity: t.max_capacity, online: !t.online },
        }),
      ),
    { success: "Saved." },
  );
  const noun = outlet.kind === "spa" ? "room" : outlet.kind === "venue" ? "space" : "table";
  return (
    <div className="grid gap-3">
      {(outlet.resources ?? []).length ? (
        <Table>
          <thead>
            <tr>
              <Th>{noun.charAt(0).toUpperCase() + noun.slice(1)}</Th>
              <Th>Seats</Th>
              <Th>Area</Th>
              <Th>Features</Th>
              <Th>Online</Th>
              <Th />
            </tr>
          </thead>
          <tbody>
            {(outlet.resources ?? []).map((t) => (
              <tr key={t.id}>
                <Td className="font-medium">{t.label}</Td>
                <Td>
                  {t.min_capacity}–{t.max_capacity}
                </Td>
                <Td>{t.zone ?? "—"}</Td>
                <Td>{t.features.join(", ") || "—"}</Td>
                <Td>
                  <button type="button" className="text-blue hover:underline" onClick={() => toggle.mutate(t)}>
                    {t.online ? "Yes" : "No"}
                  </button>
                </Td>
                <Td>
                  <button type="button" className="text-crit hover:underline" onClick={() => remove.mutate(t.id)}>
                    Remove
                  </button>
                </Td>
              </tr>
            ))}
          </tbody>
        </Table>
      ) : (
        <p className="text-sm text-muted">No {noun}s yet.</p>
      )}
      <form
        className="grid gap-2 sm:grid-cols-6"
        onSubmit={(e) => {
          e.preventDefault();
          add.mutate(undefined);
        }}
      >
        <Input aria-label="Label" placeholder={`${noun} name, e.g. T1`} required maxLength={40} value={f.label} onChange={(e) => setF({ ...f, label: e.target.value })} />
        <Input aria-label="Minimum guests" type="number" min={1} value={f.min} onChange={(e) => setF({ ...f, min: e.target.value })} />
        <Input aria-label="Maximum guests" type="number" min={1} value={f.max} onChange={(e) => setF({ ...f, max: e.target.value })} />
        <Input aria-label="Area" placeholder="Area, e.g. Terrace" value={f.zone} onChange={(e) => setF({ ...f, zone: e.target.value })} />
        <Input aria-label="Features" placeholder="window, accessible" value={f.features} onChange={(e) => setF({ ...f, features: e.target.value })} />
        <Button type="submit" variant="secondary" disabled={add.isPending}>
          Add {noun}
        </Button>
      </form>
      <ErrorNotice error={add.error ?? remove.error ?? toggle.error} />
    </div>
  );
}

function OutletDialog({ outlet, onClose }: { outlet: Outlet | null; onClose: () => void }) {
  const { api } = useSession();
  const first = outlet?.hours[0];
  const [f, setF] = useState({
    kind: (outlet?.kind ?? "restaurant") as Kind,
    name: outlet?.name ?? "",
    description: outlet?.description ?? "",
    opens: first?.opens ?? "12:00",
    closes: first?.closes ?? "22:00",
    days: outlet ? DAYS.map((_, i) => outlet.hours.some((h) => h.weekday === i)) : DAYS.map(() => true),
    keepHours: Boolean(outlet && outlet.hours.length),
    duration: String(outlet?.duration_minutes ?? 90),
    buffer: String(outlet?.buffer_minutes ?? 15),
    slot: String(outlet?.slot_minutes ?? 15),
    lead: String(outlet?.lead_minutes ?? 60),
    ahead: String(outlet?.max_days_ahead ?? 60),
    minParty: String(outlet?.min_party ?? 1),
    maxParty: String(outlet?.max_party ?? 8),
    cancelHours: String(outlet?.cancel_free_hours ?? 2),
    choose: outlet?.guest_selects_resource ?? false,
    approval: outlet?.requires_approval ?? false,
    published: outlet?.published ?? false,
    note: outlet?.policy_note ?? "",
    guestOrders: (outlet?.guest_orders ?? "approve") as GuestOrders,
  });
  const save = useAction(
    () => {
      const body: components["schemas"]["OutletIn"] = {
        kind: f.kind,
        name: f.name.trim(),
        description: f.description.trim() || null,
        duration_minutes: Number(f.duration),
        buffer_minutes: Number(f.buffer),
        slot_minutes: Number(f.slot) as components["schemas"]["OutletIn"]["slot_minutes"],
        lead_minutes: Number(f.lead),
        max_days_ahead: Number(f.ahead),
        min_party: Number(f.minParty),
        max_party: Number(f.maxParty),
        cancel_free_hours: Number(f.cancelHours),
        guest_selects_resource: f.choose,
        requires_approval: f.approval,
        published: f.published,
        policy_note: f.note.trim() || null,
        guest_orders: f.guestOrders,
        hours: f.keepHours && outlet ? undefined : f.days.flatMap((on, i) => (on ? [{ weekday: i, opens: f.opens, closes: f.closes }] : [])),
      };
      return outlet
        ? ok(api.PUT("/api/v1/outlets/{outlet_id}", { params: { path: { outlet_id: outlet.id } }, body }))
        : ok(api.POST("/api/v1/outlets", { body }));
    },
    { success: "Saved.", onDone: onClose },
  );
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const check = (k: "choose" | "approval" | "published" | "keepHours", label: string) => (
    <label className="flex items-center gap-2 text-sm">
      <input type="checkbox" checked={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.checked })} />
      {label}
    </label>
  );
  return (
    <Dialog open title={outlet ? `Edit ${outlet.name}` : "Add a restaurant or venue"} onClose={onClose} size="lg">
      <form
        className="grid gap-4 sm:grid-cols-3"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate(undefined);
        }}
      >
        <Field label="Kind">
          {(p) => (
            <Select {...p} value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value as Kind })}>
              {KINDS.map((k) => (
                <option key={k} value={k}>
                  {k}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label="Name" className="sm:col-span-2">{(p) => <Input {...p} required minLength={2} maxLength={80} value={f.name} onChange={set("name")} />}</Field>
        <Field label="Description" className="sm:col-span-3">{(p) => <Textarea {...p} rows={2} maxLength={2000} value={f.description} onChange={set("description")} />}</Field>
        <fieldset className="grid gap-2 sm:col-span-3">
          <legend className="mb-1 text-sm font-medium">Opening hours</legend>
          {outlet ? check("keepHours", "Keep the current hours") : null}
          {!f.keepHours || !outlet ? (
            <>
              <div className="flex flex-wrap gap-3 text-sm">
                {DAYS.map((d, i) => (
                  <label key={d} className="flex items-center gap-1">
                    <input type="checkbox" checked={f.days[i]} onChange={(e) => setF({ ...f, days: f.days.map((x, j) => (j === i ? e.target.checked : x)) })} />
                    {d}
                  </label>
                ))}
              </div>
              <div className="flex gap-3">
                <Input aria-label="Opens" type="time" value={f.opens} onChange={set("opens")} className="w-32" />
                <Input aria-label="Closes" type="time" value={f.closes} onChange={set("closes")} className="w-32" />
              </div>
            </>
          ) : null}
        </fieldset>
        <Field label="Visit length (min)">{(p) => <Input {...p} type="number" min={15} max={1440} value={f.duration} onChange={set("duration")} />}</Field>
        <Field label="Turnover (min)">{(p) => <Input {...p} type="number" min={0} max={240} value={f.buffer} onChange={set("buffer")} />}</Field>
        <Field label="Times every (min)">
          {(p) => (
            <Select {...p} value={f.slot} onChange={set("slot")}>
              {[5, 10, 15, 20, 30, 60].map((m) => (
                <option key={m} value={m}>
                  {m}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label="Online until (min before)">{(p) => <Input {...p} type="number" min={0} value={f.lead} onChange={set("lead")} />}</Field>
        <Field label="Bookable days ahead">{(p) => <Input {...p} type="number" min={1} max={550} value={f.ahead} onChange={set("ahead")} />}</Field>
        <Field label="Free cancellation (hours before)">{(p) => <Input {...p} type="number" min={0} max={720} value={f.cancelHours} onChange={set("cancelHours")} />}</Field>
        <Field label="Smallest party online">{(p) => <Input {...p} type="number" min={1} value={f.minParty} onChange={set("minParty")} />}</Field>
        <Field label="Largest party online">{(p) => <Input {...p} type="number" min={1} value={f.maxParty} onChange={set("maxParty")} />}</Field>
        <Field label="Policy shown to guests" className="sm:col-span-3">{(p) => <Input {...p} maxLength={1000} value={f.note} onChange={set("note")} />}</Field>
        {f.kind === "restaurant" || f.kind === "bar" ? (
          <Field label="Guests order from the table on their phone" hint="They scan the table's QR code. Alcohol always waits for a waiter's age check." className="sm:col-span-3">
            {(p) => (
              <Select {...p} value={f.guestOrders} onChange={(e) => setF({ ...f, guestOrders: e.target.value as GuestOrders })}>
                <option value="approve">Yes, a waiter confirms each order first</option>
                <option value="direct">Yes, straight to the kitchen and bar</option>
                <option value="off">No</option>
              </Select>
            )}
          </Field>
        ) : null}
        <div className="grid gap-2 sm:col-span-3">
          {check("choose", "Guests choose their own table")}
          {check("approval", "We approve each online request")}
          {check("published", "Show on the Diyneco marketplace (verified properties only)")}
        </div>
        <ErrorNotice error={save.error} className="sm:col-span-3" />
        <Button type="submit" className="sm:col-span-3" disabled={save.isPending}>
          Save
        </Button>
      </form>
    </Dialog>
  );
}
