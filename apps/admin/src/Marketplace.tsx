"use client";

import { formatMoney, ok, parseAmount } from "@diyneco/api-client";
import { Badge, Button, Card, CardHeader, ErrorNotice, Field, Input, PageHeader, Select, StatTile, Table, Td, Th } from "@diyneco/shared-ui";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { useAction } from "./common";
import { useSession } from "./session";

// Marketplace figures, commission rules and promotions (D110). Gross booking value, commission
// earned and cash held are kept apart: with pay at the property, Diyneco holds no traveller money.

function iso(offset: number): string {
  const d = new Date();
  d.setDate(d.getDate() + offset);
  return d.toISOString().slice(0, 10);
}

export function MarketplaceAdmin() {
  const { api, can } = useSession();
  const [from, setFrom] = useState(iso(-29));
  const [to, setTo] = useState(iso(0));
  const metrics = useQuery({ queryKey: ["mp-metrics", from, to], queryFn: () => ok(api.GET("/api/v1/admin/marketplace/metrics", { params: { query: { from, to } } })) });
  const m = metrics.data;
  return (
    <>
      <PageHeader
        title="Marketplace"
        description="Bookings, value and commission across live markets."
        actions={
          <div className="flex gap-2">
            <Input type="date" aria-label="From" value={from} onChange={(e) => setFrom(e.target.value)} className="w-auto" />
            <Input type="date" aria-label="To" value={to} onChange={(e) => setTo(e.target.value)} className="w-auto" />
          </div>
        }
      />
      <ErrorNotice error={metrics.error} className="mb-4" />
      {m ? (
        <div className="mb-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <StatTile label="Live properties" value={m.live_properties} />
          <StatTile label="Travellers" value={m.customers} />
          {m.by_currency.map((c) => (
            <StatTile key={`g-${c.currency}`} label={`Gross booking value (${c.currency})`} value={formatMoney(c.gross_booking_value)} hint={`${c.bookings} bookings · ${c.cancelled} cancelled · ${c.no_shows} no-shows`} />
          ))}
          {m.by_currency.map((c) => (
            <StatTile key={`c-${c.currency}`} label={`Commission earned (${c.currency})`} value={formatMoney(c.commission_earned)} hint={`${c.stays_completed} completed stays · cash held ${formatMoney(c.cash_held_by_diyneco)}`} />
          ))}
        </div>
      ) : null}
      {can("platform.billing.read") ? (
        <>
          <RulesCard />
          <PromotionsCard />
        </>
      ) : null}
    </>
  );
}

function RulesCard() {
  const { api, can } = useSession();
  const manage = can("platform.billing.manage");
  const rules = useQuery({ queryKey: ["commission-rules"], queryFn: () => ok(api.GET("/api/v1/admin/commission/rules")) });
  const [f, setF] = useState({ scope: "default", scope_key: "", rate: "15", starts_on: iso(0), note: "" });
  const add = useAction(
    () => ok(api.POST("/api/v1/admin/commission/rules", { body: { scope: f.scope as never, scope_key: f.scope_key.trim() || null, rate_bp: Math.round(Number(f.rate) * 100), starts_on: f.starts_on, ends_on: null, note: f.note.trim() || null } })),
    { success: "Commission rule added." },
  );
  return (
    <Card className="mb-6">
      <CardHeader title="Commission rules" description="The most specific rule in force on the departure date applies: property, then property type, then country, then the default." />
      <Table>
        <thead><tr><Th>Scope</Th><Th>For</Th><Th>Rate</Th><Th>From</Th><Th>Note</Th></tr></thead>
        <tbody>
          {(rules.data?.data ?? []).map((r) => (
            <tr key={r.id}><Td>{r.scope.replace("_", " ")}</Td><Td>{r.scope_key || "—"}</Td><Td>{r.rate_bp / 100}%</Td><Td>{r.starts_on}{r.ends_on ? ` to ${r.ends_on}` : ""}</Td><Td>{r.note ?? ""}</Td></tr>
          ))}
        </tbody>
      </Table>
      {manage ? (
      <form className="grid gap-3 border-t border-line px-5 py-4 md:grid-cols-5" onSubmit={(e) => { e.preventDefault(); add.mutate(undefined); }}>
        <Field label="Scope">
          {(p) => (
            <Select {...p} value={f.scope} onChange={(e) => setF({ ...f, scope: e.target.value })}>
              <option value="default">Default</option><option value="country">Country</option><option value="property_type">Property type</option><option value="property">Property</option>
            </Select>
          )}
        </Field>
        <Field label="For" hint="Country code, type or property id">{(p) => <Input {...p} disabled={f.scope === "default"} value={f.scope_key} onChange={(e) => setF({ ...f, scope_key: e.target.value })} />}</Field>
        <Field label="Rate %">{(p) => <Input {...p} inputMode="decimal" value={f.rate} onChange={(e) => setF({ ...f, rate: e.target.value })} />}</Field>
        <Field label="From">{(p) => <Input {...p} type="date" value={f.starts_on} onChange={(e) => setF({ ...f, starts_on: e.target.value })} />}</Field>
        <div className="flex items-end"><Button type="submit" disabled={add.isPending}>Add rule</Button></div>
        <ErrorNotice error={add.error} className="md:col-span-5" />
      </form>
      ) : null}
    </Card>
  );
}

function PromotionsCard() {
  const { api, can } = useSession();
  const manage = can("platform.billing.manage");
  const list = useQuery({ queryKey: ["promotions"], queryFn: () => ok(api.GET("/api/v1/admin/promotions")) });
  const [f, setF] = useState({ property_id: "", starts_on: iso(0), ends_on: iso(30), price: "0", currency: "ZAR" });
  const add = useAction(
    () => ok(api.POST("/api/v1/admin/promotions", { body: { property_id: f.property_id.trim(), starts_on: f.starts_on, ends_on: f.ends_on, price: { amount_minor: parseAmount(f.price, f.currency) ?? 0, currency: f.currency }, note: null } })),
    { success: "Promotion added. It shows labelled Sponsored." },
  );
  const cancel = useAction((id: string) => ok(api.DELETE("/api/v1/admin/promotions/{promotion_id}", { params: { path: { promotion_id: id } } })), { success: "Promotion stopped." });
  return (
    <Card className="mb-8">
      <CardHeader title="Featured placements" description="Paid placements are always labelled Sponsored and are only possible for verified, live properties." />
      <Table>
        <thead><tr><Th>Property</Th><Th>Dates</Th><Th>Price</Th><Th /></tr></thead>
        <tbody>
          {(list.data?.data ?? []).map((p) => (
            <tr key={p.id}>
              <Td>{p.property_name ?? p.property_id} {p.cancelled ? <Badge>Stopped</Badge> : <Badge tone="info">Sponsored</Badge>}</Td>
              <Td>{p.starts_on} to {p.ends_on}</Td>
              <Td>{formatMoney(p.price)}</Td>
              <Td>{manage && !p.cancelled ? <Button size="sm" variant="ghost" onClick={() => cancel.mutate(p.id)}>Stop</Button> : null}</Td>
            </tr>
          ))}
        </tbody>
      </Table>
      {manage ? (
      <form className="grid gap-3 border-t border-line px-5 py-4 md:grid-cols-6" onSubmit={(e) => { e.preventDefault(); add.mutate(undefined); }}>
        <Field label="Property id" className="md:col-span-2">{(p) => <Input {...p} required value={f.property_id} onChange={(e) => setF({ ...f, property_id: e.target.value })} />}</Field>
        <Field label="From">{(p) => <Input {...p} type="date" value={f.starts_on} onChange={(e) => setF({ ...f, starts_on: e.target.value })} />}</Field>
        <Field label="To">{(p) => <Input {...p} type="date" value={f.ends_on} onChange={(e) => setF({ ...f, ends_on: e.target.value })} />}</Field>
        <Field label={`Price (${f.currency})`}>{(p) => <Input {...p} inputMode="decimal" value={f.price} onChange={(e) => setF({ ...f, price: e.target.value })} />}</Field>
        <div className="flex items-end"><Button type="submit" disabled={add.isPending}>Add</Button></div>
        <ErrorNotice error={add.error ?? cancel.error} className="md:col-span-6" />
      </form>
      ) : null}
    </Card>
  );
}
