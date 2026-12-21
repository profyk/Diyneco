"use client";

import { type components, formatMoney, ok } from "@diyneco/api-client";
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
import Link from "next/link";
import { useState } from "react";

import { isoDay, useAction } from "../common";
import { useSession } from "../session";

// Bookings (D104): every booking from the marketplace, the phone or the desk, priced by the
// server and frozen with its cancellation policy. A booking is also a reserved stay, so
// check-in, the rack and the folio work as for any reservation.

type Booking = components["schemas"]["BookingOut"];
type Status = Booking["status"];
type ReasonCode = components["schemas"]["CancelIn"]["reason_code"];

const TONES: Record<Status, "neutral" | "info" | "good" | "warn" | "crit"> = {
  held: "warn",
  confirmed: "good",
  cancelled: "crit",
  no_show: "crit",
  expired: "neutral",
  completed: "neutral",
};
const CHANNELS: Record<string, string> = { marketplace: "Marketplace", direct: "Direct", phone: "Phone", walk_in: "Walk-in" };
const REASONS: Record<ReasonCode, string> = {
  guest_request: "The guest asked to cancel",
  death_or_hospitalisation: "Death or hospitalisation (no fee; evidence seen)",
  property_request: "The property cannot host the guest (no fee)",
  other: "Other",
};

export function Bookings() {
  const { api, can } = useSession();
  const [status, setStatus] = useState<Status | "">("confirmed");
  const [creating, setCreating] = useState(false);
  const [open, setOpen] = useState<Booking | null>(null);
  const list = useQuery({
    queryKey: ["bookings", status],
    queryFn: () =>
      ok(api.GET("/api/v1/bookings", { params: { query: { status: status || undefined, arriving_from: status === "confirmed" ? isoDay(0) : undefined } } })),
  });
  const rows = list.data?.data ?? [];
  return (
    <>
      <PageHeader
        title="Bookings"
        description="Reservations from the marketplace, the phone and the desk, at the price and policy the guest agreed."
        actions={
          <div className="flex gap-2">
            <Select aria-label="Status" value={status} onChange={(e) => setStatus(e.target.value as Status | "")} className="w-auto">
              <option value="confirmed">Upcoming</option>
              <option value="held">Held</option>
              <option value="cancelled">Cancelled</option>
              <option value="no_show">No-shows</option>
              <option value="">All</option>
            </Select>
            {can("stays.manage") ? <Button onClick={() => setCreating(true)}>New booking</Button> : null}
          </div>
        }
      />
      <ErrorNotice error={list.error} />
      {list.isLoading ? <Skeleton className="h-48" /> : null}
      {!list.isLoading && rows.length === 0 ? <EmptyState title="No bookings here" body="Bookings appear as soon as they are made." /> : null}
      {rows.length ? (
        <Card className="overflow-x-auto">
          <Table>
            <thead>
              <tr>
                <Th>Reference</Th>
                <Th>Guest</Th>
                <Th>Stay</Th>
                <Th>Room</Th>
                <Th>Total</Th>
                <Th>Status</Th>
              </tr>
            </thead>
            <tbody>
              {rows.map((b) => (
                <tr key={b.id}>
                  <Td>
                    <button type="button" className="font-mono font-medium text-brand hover:underline" onClick={() => setOpen(b)}>
                      {b.reference}
                    </button>
                    <div className="text-xs text-muted">{CHANNELS[b.channel] ?? b.channel}</div>
                  </Td>
                  <Td>
                    {b.guest_name}
                    <div className="text-xs text-muted">
                      {b.adults} adult{b.adults === 1 ? "" : "s"}
                      {b.children ? `, ${b.children} children` : ""}
                    </div>
                  </Td>
                  <Td className="tabular-nums">
                    {b.arrival_date} → {b.departure_date}
                    <div className="text-xs text-muted">{b.nights} nights</div>
                  </Td>
                  <Td>
                    {b.room_type.name}
                    <div className="text-xs text-muted">Room {b.room ?? "—"}</div>
                  </Td>
                  <Td className="tabular-nums">{formatMoney(b.total)}</Td>
                  <Td>
                    <Badge tone={TONES[b.status]}>{b.status.replace("_", "-")}</Badge>
                  </Td>
                </tr>
              ))}
            </tbody>
          </Table>
        </Card>
      ) : null}
      <Policies />
      {creating ? <NewBooking onClose={() => setCreating(false)} /> : null}
      {open ? <BookingDialog booking={open} onClose={() => setOpen(null)} /> : null}
    </>
  );
}

function NewBooking({ onClose }: { onClose: () => void }) {
  const { api } = useSession();
  const types = useQuery({ queryKey: ["room-types"], queryFn: () => ok(api.GET("/api/v1/room-types")) });
  const policies = useQuery({ queryKey: ["cancellation-policies"], queryFn: () => ok(api.GET("/api/v1/cancellation-policies")) });
  const [f, setF] = useState({
    room_type_id: "",
    arrival: isoDay(0),
    departure: isoDay(1),
    adults: "2",
    children: "0",
    guest_name: "",
    guest_email: "",
    guest_phone: "",
    special_requests: "",
    policy_id: "",
    channel: "phone" as "phone" | "direct" | "walk_in",
  });
  const typeId = f.room_type_id || types.data?.data[0]?.id || "";
  const quote = useQuery({
    queryKey: ["quote", typeId, f.arrival, f.departure, f.adults, f.children],
    enabled: Boolean(typeId) && f.departure > f.arrival,
    queryFn: () =>
      ok(
        api.POST("/api/v1/pricing/quote", {
          body: { room_type_id: typeId, arrival: f.arrival, departure: f.departure, adults: Number(f.adults), children: Number(f.children) },
        }),
      ),
  });
  const book = useAction(
    () =>
      ok(
        api.POST("/api/v1/bookings", {
          body: {
            room_type_id: typeId,
            arrival: f.arrival,
            departure: f.departure,
            adults: Number(f.adults),
            children: Number(f.children),
            guest_name: f.guest_name.trim(),
            guest_email: f.guest_email.trim() || null,
            guest_phone: f.guest_phone.trim() || null,
            special_requests: f.special_requests.trim() || null,
            policy_id: f.policy_id || null,
            channel: f.channel,
            expected_total_minor: quote.data?.total.amount_minor ?? null,
          },
        }),
      ),
    { success: (b) => `Booked: ${b.reference}, room ${b.room}.`, onDone: onClose },
  );
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const q = quote.data;
  return (
    <Dialog open title="New booking" onClose={onClose} size="lg">
      <form
        className="grid gap-4 sm:grid-cols-2"
        onSubmit={(e) => {
          e.preventDefault();
          book.mutate(undefined);
        }}
      >
        <Field label="Room type" className="sm:col-span-2">
          {(p) => (
            <Select {...p} value={typeId} onChange={set("room_type_id")}>
              {(types.data?.data ?? []).map((t) => (
                <option key={t.id} value={t.id}>
                  {t.name}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label="Check-in">{(p) => <Input {...p} type="date" min={isoDay(0)} value={f.arrival} onChange={set("arrival")} />}</Field>
        <Field label="Check-out">{(p) => <Input {...p} type="date" min={f.arrival} value={f.departure} onChange={set("departure")} />}</Field>
        <Field label="Adults">{(p) => <Input {...p} type="number" min={1} max={20} value={f.adults} onChange={set("adults")} />}</Field>
        <Field label="Children">{(p) => <Input {...p} type="number" min={0} max={20} value={f.children} onChange={set("children")} />}</Field>
        <Field label="Guest name" className="sm:col-span-2">{(p) => <Input {...p} required minLength={2} maxLength={120} value={f.guest_name} onChange={set("guest_name")} />}</Field>
        <Field label="Email" hint="The confirmation is sent here">{(p) => <Input {...p} type="email" value={f.guest_email} onChange={set("guest_email")} />}</Field>
        <Field label="Phone" hint="e.g. +27821234567">{(p) => <Input {...p} type="tel" value={f.guest_phone} onChange={set("guest_phone")} />}</Field>
        <Field label="Cancellation policy">
          {(p) => (
            <Select {...p} value={f.policy_id} onChange={set("policy_id")}>
              <option value="">Default</option>
              {(policies.data?.data ?? []).map((x) => (
                <option key={x.id} value={x.id}>
                  {x.name}
                  {x.is_default ? " (default)" : ""}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label="Taken by">
          {(p) => (
            <Select {...p} value={f.channel} onChange={(e) => setF({ ...f, channel: e.target.value as typeof f.channel })}>
              <option value="phone">Phone</option>
              <option value="direct">Email or website</option>
              <option value="walk_in">Walk-in</option>
            </Select>
          )}
        </Field>
        <Field label="Special requests" className="sm:col-span-2">
          {(p) => <Textarea {...p} rows={2} maxLength={1000} value={f.special_requests} onChange={set("special_requests")} />}
        </Field>
        <div className="sm:col-span-2 rounded border border-line p-3 text-sm">
          {quote.isLoading ? "Pricing…" : null}
          {quote.error ? <ErrorNotice error={quote.error} /> : null}
          {q ? (
            q.bookable ? (
              <p>
                <strong>{formatMoney(q.total)}</strong> for {q.nights.length} night{q.nights.length === 1 ? "" : "s"} (includes {formatMoney(q.vat)} VAT
                {q.charges.length ? ` and ${q.charges.map((c) => c.name).join(", ")}` : ""}). {q.available} free.
              </p>
            ) : (
              <ul className="list-disc pl-5 text-crit">
                {q.problems.map((p) => (
                  <li key={p.code}>{p.message}</li>
                ))}
              </ul>
            )
          ) : null}
        </div>
        <ErrorNotice error={book.error} className="sm:col-span-2" />
        <Button type="submit" className="sm:col-span-2" disabled={!q?.bookable || book.isPending}>
          Book at {q ? formatMoney(q.total) : "…"}
        </Button>
      </form>
    </Dialog>
  );
}

function BookingDialog({ booking, onClose }: { booking: Booking; onClose: () => void }) {
  const { api, can } = useSession();
  const full = useQuery({
    queryKey: ["booking", booking.id],
    queryFn: () => ok(api.GET("/api/v1/bookings/{booking_id}", { params: { path: { booking_id: booking.id } } })),
  });
  const [code, setCode] = useState<ReasonCode>("guest_request");
  const [reason, setReason] = useState("");
  const path = { params: { path: { booking_id: booking.id } } };
  const cancel = useAction(
    () => ok(api.POST("/api/v1/bookings/{booking_id}/cancel", { ...path, body: { reason_code: code, reason: reason.trim() || null } })),
    { success: (b) => `Cancelled. Fee under the policy: ${b.cancellation_fee ? formatMoney(b.cancellation_fee) : "none"}.`, onDone: onClose },
  );
  const noShow = useAction(() => ok(api.POST("/api/v1/bookings/{booking_id}/no-show", path)), {
    success: (b) => `Marked as a no-show. Fee: ${b.cancellation_fee ? formatMoney(b.cancellation_fee) : "none"}.`,
    onDone: onClose,
  });
  const confirm = useAction(() => ok(api.POST("/api/v1/bookings/{booking_id}/confirm", path)), { success: "Confirmed.", onDone: onClose });
  const pdf = useAction(
    async () => {
      const file = (await ok(api.GET("/api/v1/bookings/{booking_id}/confirmation.pdf", { ...path, parseAs: "blob" }))) as unknown as Blob;
      const url = URL.createObjectURL(file);
      const a = document.createElement("a");
      a.href = url;
      a.download = `diyneco-${booking.reference}.pdf`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    },
  );
  const b = full.data ?? booking;
  const live = b.status === "confirmed" || b.status === "held";
  return (
    <Dialog open title={`Booking ${b.reference}`} onClose={onClose} size="lg">
      <div className="grid gap-4 text-sm">
        <div className="grid gap-1">
          <p>
            <Badge tone={TONES[b.status]}>{b.status}</Badge> {b.guest_name} · {b.guest_email ?? "no email"} · {b.guest_phone ?? "no phone"}
          </p>
          <p>
            {b.room_type.name}, room {b.room ?? "—"} · {b.arrival_date} → {b.departure_date} ·{" "}
            <Link className="text-brand hover:underline" href={`/stays/${b.stay_id}`}>
              Open the stay
            </Link>
          </p>
          {b.special_requests ? <p className="text-muted">Requests: {b.special_requests}</p> : null}
        </div>
        <div className="rounded border border-line p-3">
          <p className="font-semibold">Agreed price: {formatMoney(b.total)}</p>
          <p className="mt-1 text-muted">{String(b.policy.description ?? "")}</p>
          {b.cancellation_fee ? <p className="mt-1">Cancellation fee: {formatMoney(b.cancellation_fee)}</p> : null}
        </div>
        {b.status === "confirmed" || b.status === "completed" ? (
          <div className="grid gap-2">
            <Button variant="secondary" onClick={() => pdf.mutate(undefined)} disabled={pdf.isPending}>
              Download confirmation (PDF)
            </Button>
            <ErrorNotice error={pdf.error} />
          </div>
        ) : null}
        {b.status === "confirmed" && b.stay_status === "reserved" && can("stays.manage") ? (
          <ChangeDates key={b.version} booking={b} onClose={onClose} />
        ) : null}
        {full.data?.events?.length ? (
          <ol className="grid gap-1 text-xs text-muted">
            {full.data.events.map((e, i) => (
              <li key={i}>
                {new Date(e.at).toLocaleString()} · {e.action} {e.note ? `· ${e.note}` : ""}
              </li>
            ))}
          </ol>
        ) : null}
        {live && can("stays.manage") ? (
          <div className="grid gap-3 border-t border-line pt-3">
            {b.status === "held" ? <Button onClick={() => confirm.mutate(undefined)}>Confirm booking</Button> : null}
            <Field label="Cancel because">
              {(p) => (
                <Select {...p} value={code} onChange={(e) => setCode(e.target.value as ReasonCode)}>
                  {Object.entries(REASONS).map(([k, v]) => (
                    <option key={k} value={k}>
                      {v}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
            <Field label="Note">{(p) => <Input {...p} maxLength={1000} value={reason} onChange={(e) => setReason(e.target.value)} />}</Field>
            <div className="flex flex-wrap gap-2">
              <Button variant="danger" onClick={() => cancel.mutate(undefined)} disabled={cancel.isPending}>
                Cancel booking
              </Button>
              {b.status === "confirmed" ? (
                <Button variant="secondary" onClick={() => noShow.mutate(undefined)} disabled={noShow.isPending}>
                  Mark no-show
                </Button>
              ) : null}
            </div>
            <ErrorNotice error={cancel.error ?? noShow.error ?? confirm.error} />
          </div>
        ) : null}
      </div>
    </Dialog>
  );
}

/** New dates are priced by the server first; the change goes through only at that total (D112). */
function ChangeDates({ booking, onClose }: { booking: Booking; onClose: () => void }) {
  const { api } = useSession();
  const [arrival, setArrival] = useState(booking.arrival_date);
  const [departure, setDeparture] = useState(booking.departure_date);
  const path = { params: { path: { booking_id: booking.id } } };
  const moved = (arrival !== booking.arrival_date || departure !== booking.departure_date) && departure > arrival;
  const quote = useQuery({
    queryKey: ["change-quote", booking.id, arrival, departure],
    enabled: moved,
    queryFn: () => ok(api.POST("/api/v1/bookings/{booking_id}/change-quote", { ...path, body: { arrival, departure } })),
  });
  const q = moved ? quote.data : undefined;
  const change = useAction(
    (total: number) =>
      ok(api.POST("/api/v1/bookings/{booking_id}/change-dates", { ...path, body: { arrival, departure, expected_total_minor: total } })),
    { success: (b) => `Moved to ${b.arrival_date}, room ${b.room}.`, onDone: onClose },
  );
  return (
    <div className="grid gap-3 rounded border border-line p-3">
      <p className="font-semibold">Change dates</p>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Check-in">{(p) => <Input {...p} type="date" min={isoDay(0)} value={arrival} onChange={(e) => setArrival(e.target.value)} />}</Field>
        <Field label="Check-out">{(p) => <Input {...p} type="date" min={arrival} value={departure} onChange={(e) => setDeparture(e.target.value)} />}</Field>
      </div>
      {moved && quote.isLoading ? <p>Pricing…</p> : null}
      {q ? (
        <p>
          New total <strong>{formatMoney(q.new_total)}</strong>, was {formatMoney(q.current_total)}. The cancellation policy stays the same.
        </p>
      ) : null}
      <ErrorNotice error={(moved ? quote.error : null) ?? change.error} />
      <Button variant="secondary" disabled={!q || change.isPending} onClick={() => q && change.mutate(q.new_total.amount_minor)}>
        Move booking
      </Button>
    </div>
  );
}

function Policies() {
  const { api, can } = useSession();
  const list = useQuery({ queryKey: ["cancellation-policies"], queryFn: () => ok(api.GET("/api/v1/cancellation-policies")) });
  const [adding, setAdding] = useState(false);
  return (
    <Card className="mt-6 mb-8">
      <CardHeader
        title="Cancellation policies"
        description="Shown to guests before they book and frozen on each booking. By law no fee is charged when a stay cannot go ahead because of death or hospitalisation."
        actions={can("rooms.manage") ? <Button variant="secondary" onClick={() => setAdding(true)}>Add policy</Button> : null}
      />
      <ul className="divide-y divide-line text-sm">
        {(list.data?.data ?? []).map((p) => (
          <li key={p.id} className="px-5 py-3">
            <span className="font-medium">{p.name}</span> {p.is_default ? <Badge tone="info">Default</Badge> : null}{" "}
            {p.non_refundable ? <Badge tone="warn">Non-refundable</Badge> : null}
            <p className="text-muted">{p.description}</p>
          </li>
        ))}
      </ul>
      {adding ? <PolicyDialog onClose={() => setAdding(false)} /> : null}
    </Card>
  );
}

function PolicyDialog({ onClose }: { onClose: () => void }) {
  const { api } = useSession();
  const [f, setF] = useState({ name: "", free_days: "7", mid_days: "", mid_pct: "", late_pct: "50", no_show_pct: "100", non_refundable: false, is_default: false });
  const pct = (v: string) => Math.round(Number(v || 0) * 100);
  const save = useAction(
    () => {
      const tiers = [];
      if (!f.non_refundable && f.free_days) tiers.push({ min_days: Number(f.free_days), fee_bp: 0 });
      if (!f.non_refundable && f.mid_days) tiers.push({ min_days: Number(f.mid_days), fee_bp: pct(f.mid_pct) });
      return ok(
        api.POST("/api/v1/cancellation-policies", {
          body: {
            name: f.name.trim(),
            tiers,
            late_fee_bp: f.non_refundable ? 10000 : pct(f.late_pct),
            no_show_fee_bp: pct(f.no_show_pct),
            non_refundable: f.non_refundable,
            is_default: f.is_default,
          },
        }),
      );
    },
    { success: "Policy saved.", onDone: onClose },
  );
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  return (
    <Dialog open title="Add a cancellation policy" onClose={onClose}>
      <form
        className="grid gap-4"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate(undefined);
        }}
      >
        <Field label="Name">{(p) => <Input {...p} required minLength={2} maxLength={80} value={f.name} onChange={set("name")} />}</Field>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={f.non_refundable} onChange={(e) => setF({ ...f, non_refundable: e.target.checked })} />
          Non-refundable (guests see a clear warning)
        </label>
        {!f.non_refundable ? (
          <>
            <Field label="Free cancellation until (days before arrival)">{(p) => <Input {...p} type="number" min={0} max={365} value={f.free_days} onChange={set("free_days")} />}</Field>
            <div className="grid grid-cols-2 gap-3">
              <Field label="Then, until (days before)">{(p) => <Input {...p} type="number" min={0} max={365} value={f.mid_days} onChange={set("mid_days")} />}</Field>
              <Field label="Fee (% of stay)">{(p) => <Input {...p} type="number" min={0} max={100} value={f.mid_pct} onChange={set("mid_pct")} />}</Field>
            </div>
            <Field label="Later cancellation fee (% of stay)">{(p) => <Input {...p} type="number" min={0} max={100} value={f.late_pct} onChange={set("late_pct")} />}</Field>
          </>
        ) : null}
        <Field label="No-show fee (% of stay)">{(p) => <Input {...p} type="number" min={0} max={100} value={f.no_show_pct} onChange={set("no_show_pct")} />}</Field>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={f.is_default} onChange={(e) => setF({ ...f, is_default: e.target.checked })} />
          Use for new bookings by default
        </label>
        <ErrorNotice error={save.error} />
        <Button type="submit" disabled={save.isPending}>
          Save
        </Button>
      </form>
    </Dialog>
  );
}
