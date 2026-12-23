"use client";

import type { components } from "@diyneco/api-client";
import { FloorPlanDrawing, type TableLook } from "@diyneco/shared-ui";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import type { Outlet } from "../api";
import { call, problemText } from "../client";
import { useSession } from "../Session";

type Availability = components["schemas"]["AvailabilityOut"];
type Plan = components["schemas"]["PublicFloorPlan"];
type Reservation = components["schemas"]["TravellerReservation"];
type Start = { date: string; party: string; time: string; table: string };

const field = "rounded-lg border border-line bg-surface px-3 py-2";

function tomorrow(): string {
  const d = new Date();
  d.setDate(d.getDate() + 1);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

/** Reserve a table: day and guests, a free time, then (where the restaurant allows it) a table on
 * its floor plan or from the list. The server checks everything again when the guest confirms. */
export function ReserveForm({ slug, property, outlet, start }: { slug: string; property: string; outlet: Outlet; start: Start }) {
  const { customer, ready, t } = useSession();
  const [f, setF] = useState({ date: start.date || tomorrow(), party: start.party || String(Math.max(2, outlet.min_party)), time: start.time, table: start.table });
  const [slots, setSlots] = useState<Availability | null>(null);
  const [plans, setPlans] = useState<Plan[]>([]);
  const [planId, setPlanId] = useState("");
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [occasion, setOccasion] = useState("");
  const [requests, setRequests] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [done, setDone] = useState<Reservation | null>(null);
  const base = `/marketplace/properties/${encodeURIComponent(slug)}/outlets/${outlet.id}`;

  const load = useCallback(async () => {
    setSlots(null);
    try {
      setSlots(await call<Availability>("GET", `${base}/availability?${new URLSearchParams({ date: f.date, party: f.party || "1" })}`));
      return true;
    } catch (e) {
      setProblem(problemText(e));
      return false;
    }
  }, [base, f.date, f.party]);

  useEffect(() => {
    setProblem(null);
    void load();
  }, [load]);
  useEffect(() => {
    if (outlet.guest_selects_resource) call<{ data: Plan[] }>("GET", `${base}/floor-plans`).then((r) => setPlans(r.data)).catch(() => setPlans([]));
  }, [base, outlet.guest_selects_resource]);

  if (done) {
    return (
      <div className="rounded-2xl border border-good/30 bg-good-bg p-6">
        <h1 className="font-display text-2xl font-semibold text-green">✓ {done.status === "pending_approval" ? t.table_requested : t.table_booked}</h1>
        <p className="mt-2">{t.reference}: <strong className="font-mono text-lg">{done.reference}</strong></p>
        <p className="mt-1 text-sm text-muted">
          {outlet.name}, {property} · {done.local_date} {done.local_time} · {done.party_size} {t.guests.toLowerCase()}
          {done.resources.length ? ` · ${t.table} ${done.resources.map((x) => x.label).join(" + ")}` : ""}
        </p>
        <Link href="/account" className="mt-4 inline-block rounded-lg bg-brand px-4 py-2 text-white">{t.my_bookings}</Link>
      </div>
    );
  }

  const slot = slots?.slots.find((s) => s.time === f.time && s.available);
  const free = slot?.resources ?? [];
  const chosen = free.find((r) => r.id === f.table);
  const plan = plans.find((p) => p.id === planId) ?? plans[0];
  const looks: Record<string, TableLook> = {};
  for (const o of plans.flatMap((p) => p.objects)) {
    if (o.kind !== "table" || !o.resource_id) continue;
    const r = free.find((x) => x.id === o.resource_id);
    looks[o.resource_id] = r
      ? { label: r.label, sub: `${r.max_capacity}`, tone: r.id === f.table ? "selected" : "free", description: `${r.max_capacity} ${t.seats}` }
      : { label: o.label ?? "", tone: "off" };
  }
  const here = `/reserve?${new URLSearchParams({ slug, outlet: outlet.id, date: f.date, party: f.party, time: f.time, table: f.table })}`;
  return (
    <form
      className="grid gap-6 rounded-2xl border border-line bg-surface p-5"
      onSubmit={async (e) => {
        e.preventDefault();
        setBusy(true);
        setProblem(null);
        try {
          setDone(
            await call<Reservation>(
              "POST",
              "/customer/reservations",
              {
                slug,
                outlet_id: outlet.id,
                date: f.date,
                time: f.time,
                party_size: Number(f.party),
                resource_ids: chosen ? [chosen.id] : null,
                guest_name: name.trim() || null,
                guest_phone: phone.trim() || null,
                occasion: occasion.trim() || null,
                special_requests: requests.trim() || null,
              },
              { idem: true },
            ),
          );
        } catch (err) {
          const text = problemText(err);
          await load(); // someone may have taken it: show what is free now
          setProblem(text);
        } finally {
          setBusy(false);
        }
      }}
    >
      <div>
        <h1 className="font-display text-2xl font-semibold">{t.reserve_table}: {outlet.name}</h1>
        <p className="text-sm text-muted">{property}</p>
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="grid gap-1 text-sm">{t.date}<input className={field} type="date" required value={f.date} onChange={(e) => setF({ ...f, date: e.target.value, time: "", table: "" })} /></label>
        <label className="grid gap-1 text-sm">{t.guests}<input className={field} type="number" required min={outlet.min_party} max={outlet.max_party} value={f.party} onChange={(e) => setF({ ...f, party: e.target.value, table: "" })} /></label>
      </div>
      <fieldset>
        <legend className="mb-2 text-sm font-semibold">{t.time}</legend>
        {slots === null && !problem ? <p className="text-muted">…</p> : null}
        {slots && !slots.slots.some((s) => s.available) ? <p className="text-sm text-muted">{t.no_times}</p> : null}
        <div className="flex flex-wrap gap-2">
          {slots?.slots.map((s) => (
            <button key={s.time} type="button" disabled={!s.available} aria-pressed={f.time === s.time} onClick={() => setF({ ...f, time: s.time, table: "" })} className={`rounded-full border px-3 py-1.5 text-sm tabular-nums disabled:line-through disabled:opacity-40 ${f.time === s.time ? "border-blue bg-blue text-white" : "border-line"}`}>{s.time}</button>
          ))}
        </div>
      </fieldset>
      {slot && outlet.guest_selects_resource ? (
        <fieldset className="grid gap-3">
          <legend className="mb-2 text-sm font-semibold">{t.choose_table}</legend>
          {plans.length > 1 ? (
            <div className="flex flex-wrap gap-2">
              {plans.map((p) => (
                <button key={p.id} type="button" aria-pressed={p.id === plan?.id} onClick={() => setPlanId(p.id)} className={`rounded-full border px-3 py-1 text-sm ${p.id === plan?.id ? "border-blue bg-tint text-blue" : "border-line"}`}>{p.name}{p.level === 0 ? "" : ` · ${p.level_name}`}</button>
              ))}
            </div>
          ) : null}
          {plan ? <FloorPlanDrawing width={plan.width} height={plan.height} objects={plan.objects} title={plan.name} tables={looks} onTable={(id) => setF({ ...f, table: f.table === id ? "" : id })} /> : null}
          <label className="grid gap-1 text-sm">
            {t.table}
            <select className={field} value={chosen?.id ?? ""} onChange={(e) => setF({ ...f, table: e.target.value })}>
              <option value="">{t.any_table}</option>
              {free.map((r) => <option key={r.id} value={r.id}>{[r.label, `${r.max_capacity} ${t.seats}`, r.zone, r.features.join(", ")].filter(Boolean).join(" · ")}</option>)}
            </select>
          </label>
        </fieldset>
      ) : null}
      {!ready ? null : !customer ? (
        <p className="rounded-xl bg-tint p-4 text-sm">
          <Link href={`/account/sign-in?next=${encodeURIComponent(here)}`} className="font-semibold text-blue">{t.sign_in}</Link> / <Link href={`/account/sign-up?next=${encodeURIComponent(here)}`} className="font-semibold text-blue">{t.sign_up}</Link>
        </p>
      ) : (
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="grid gap-1 text-sm">{t.name}<input className={field} placeholder={customer.name} minLength={2} maxLength={120} value={name} onChange={(e) => setName(e.target.value)} /></label>
          <label className="grid gap-1 text-sm">{t.phone}<input className={field} type="tel" placeholder={customer.phone ?? "+27…"} value={phone} onChange={(e) => setPhone(e.target.value)} /></label>
          <label className="grid gap-1 text-sm">{t.occasion}<input className={field} maxLength={60} value={occasion} onChange={(e) => setOccasion(e.target.value)} /></label>
          <label className="grid gap-1 text-sm">{t.special_requests}<input className={field} maxLength={1000} value={requests} onChange={(e) => setRequests(e.target.value)} /></label>
        </div>
      )}
      {problem ? <p role="alert" className="rounded-lg bg-crit-bg p-3 text-sm text-crit">{problem}</p> : null}
      {customer ? <button disabled={busy || !slot} className="rounded-lg bg-green px-5 py-3 font-semibold text-white disabled:opacity-50">{busy ? "…" : `${t.reserve_table}${slot ? ` · ${f.time}` : ""}`}</button> : null}
      <p className="text-xs text-muted">{t.free_cancel_hours.replace("{n}", String(outlet.cancel_free_hours))} {outlet.policy_note}</p>
    </form>
  );
}
