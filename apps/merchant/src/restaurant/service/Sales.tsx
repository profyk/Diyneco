"use client";

import { formatMoney, ok } from "@diyneco/api-client";
import { Card, CardHeader, EmptyState, ErrorNotice, Field, Input, Skeleton, StatTile, Table, Td, Th } from "@diyneco/shared-ui";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { isoDay } from "../../common";
import { useSession } from "../../session";
import type { Outlet } from "../shared";

const METHOD: Record<string, string> = { cash: "Cash", card_terminal: "Card", room_charge: "Charged to rooms", online: "Online" };

/** What was sold on paid bills, for a day or a range. */
export function Sales({ outlet }: { outlet: Outlet }) {
  const { api } = useSession();
  const [start, setStart] = useState(isoDay(0));
  const [end, setEnd] = useState(isoDay(0));
  const q = useQuery({
    queryKey: ["outlet-sales", outlet.id, start, end],
    enabled: Boolean(start && end),
    queryFn: () => ok(api.GET("/api/v1/outlets/{outlet_id}/sales", { params: { path: { outlet_id: outlet.id }, query: { start, end } } })),
  });
  const r = q.data;
  return (
    <section className="grid gap-4">
      <div className="flex flex-wrap gap-3">
        <Field label="From">{(p) => <Input {...p} type="date" value={start} onChange={(e) => setStart(e.target.value)} />}</Field>
        <Field label="To">{(p) => <Input {...p} type="date" value={end} onChange={(e) => setEnd(e.target.value)} />}</Field>
      </div>
      <ErrorNotice error={q.error} />
      {q.isLoading ? <Skeleton className="h-40" /> : null}
      {r ? (
        <>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <StatTile label="Sales (VAT included)" value={formatMoney(r.sales)} />
            <StatTile label="Bills" value={String(r.bills)} />
            <StatTile label="Average per guest" value={formatMoney(r.average_per_cover)} />
            <StatTile label="Tips (not sales)" value={formatMoney(r.tips)} />
          </div>
          <p className="text-sm text-muted">Included service (not sales): {formatMoney(r.service)}. VAT included: {formatMoney(r.vat)}. Voided after sending: {r.voided_items} {r.voided_items === 1 ? "item" : "items"}, {formatMoney(r.voided)}.</p>
          {r.bills === 0 ? <EmptyState title="No paid bills in this period" /> : null}
          {r.bills ? (
            <div className="grid gap-4 lg:grid-cols-2">
              <Card>
                <CardHeader title="By payment" />
                <Table>
                  <thead><tr><Th>Method</Th><Th className="text-right">Sales</Th><Th className="text-right">Tips</Th></tr></thead>
                  <tbody>{r.by_method.map((m) => <tr key={m.method}><Td>{METHOD[m.method] ?? m.method}</Td><Td className="text-right tabular-nums">{formatMoney(m.amount)}</Td><Td className="text-right tabular-nums">{formatMoney(m.tips)}</Td></tr>)}</tbody>
                </Table>
              </Card>
              <Card>
                <CardHeader title="By waiter" />
                <Table>
                  <thead><tr><Th>Name</Th><Th className="text-right">Bills</Th><Th className="text-right">Sales</Th><Th className="text-right">Tips</Th></tr></thead>
                  <tbody>{r.by_server.map((m, n) => <tr key={n}><Td>{m.name}</Td><Td className="text-right tabular-nums">{m.bills}</Td><Td className="text-right tabular-nums">{formatMoney(m.amount)}</Td><Td className="text-right tabular-nums">{formatMoney(m.tips)}</Td></tr>)}</tbody>
                </Table>
              </Card>
              <Card className="lg:col-span-2">
                <CardHeader title="By item" />
                <Table>
                  <thead><tr><Th>Item</Th><Th className="text-right">Sold</Th><Th className="text-right">Sales</Th></tr></thead>
                  <tbody>{r.items.map((m) => <tr key={m.name}><Td>{m.name}</Td><Td className="text-right tabular-nums">{m.quantity}</Td><Td className="text-right tabular-nums">{formatMoney(m.amount)}</Td></tr>)}</tbody>
                </Table>
              </Card>
            </div>
          ) : null}
        </>
      ) : null}
    </section>
  );
}
