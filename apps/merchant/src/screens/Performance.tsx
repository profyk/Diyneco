"use client";

import { formatMoney, ok } from "@diyneco/api-client";
import { Card, CardHeader, ErrorNotice, Input, PageHeader, Skeleton, StatTile, Table, Td, Th } from "@diyneco/shared-ui";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { isoDay } from "../common";
import { useSession } from "../session";

// Accommodation performance and the marketplace commission statement (D110). Every figure is
// computed by the server from posted folio entries, stays and frozen booking snapshots.

export function Performance() {
  const { api, can } = useSession();
  const [from, setFrom] = useState(isoDay(-29));
  const [to, setTo] = useState(isoDay(0));
  const [month, setMonth] = useState(isoDay(0).slice(0, 7));
  const kpis = useQuery({ queryKey: ["kpis", from, to], queryFn: () => ok(api.GET("/api/v1/reports/accommodation", { params: { query: { from, to } } })) });
  const statement = useQuery({
    queryKey: ["commission", month],
    enabled: can("reports.finance"),
    queryFn: () => ok(api.GET("/api/v1/reports/commission", { params: { query: { month: `${month}-01` } } })),
  });
  const k = kpis.data;
  return (
    <>
      <PageHeader
        title="Performance"
        description="Occupancy, average daily rate and revenue per available room, and what you owe Diyneco in marketplace commission."
        actions={
          <div className="flex items-center gap-2">
            <Input type="date" aria-label="From" value={from} onChange={(e) => setFrom(e.target.value)} className="w-auto" />
            <Input type="date" aria-label="To" value={to} onChange={(e) => setTo(e.target.value)} className="w-auto" />
          </div>
        }
      />
      <ErrorNotice error={kpis.error} className="mb-4" />
      {kpis.isLoading ? <Skeleton className="h-28" /> : null}
      {k ? (
        <>
          <div className="mb-6 grid grid-cols-2 gap-3 lg:grid-cols-5">
            <StatTile label="Occupancy" value={`${k.occupancy_pct}%`} />
            <StatTile label="ADR" value={formatMoney(k.adr)} />
            <StatTile label="RevPAR" value={formatMoney(k.revpar)} />
            <StatTile label="Room revenue (excl. VAT)" value={formatMoney(k.revenue)} />
            <StatTile label="Cancellations" value={`${k.cancellation_pct}%`} />
          </div>
          <Card className="mb-6">
            <CardHeader title="Bookings by channel" description={`${k.occupied_room_nights} of ${k.available_room_nights} room-nights sold`} />
            <Table>
              <thead><tr><Th>Channel</Th><Th>Bookings</Th><Th>Cancelled</Th><Th>Value</Th></tr></thead>
              <tbody>
                {k.channels.map((c) => (
                  <tr key={c.channel}><Td className="capitalize">{c.channel.replace("_", " ")}</Td><Td>{c.bookings}</Td><Td>{c.cancelled}</Td><Td>{formatMoney(c.value)}</Td></tr>
                ))}
              </tbody>
            </Table>
          </Card>
        </>
      ) : null}
      {can("reports.finance") ? (
        <Card className="mb-8">
          <CardHeader
            title="Marketplace commission"
            description="One line per completed marketplace stay. Commission is on accommodation excluding VAT and levies; it is billed separately from your subscription."
            actions={<Input type="month" aria-label="Month" value={month} onChange={(e) => setMonth(e.target.value)} className="w-auto" />}
          />
          <ErrorNotice error={statement.error} className="mx-5 mt-3" />
          {statement.data?.totals.map((t) => (
            <p key={t.currency} className="px-5 pt-3 text-sm">
              {t.stays} stays · bookings {formatMoney(t.gross)} · <strong>commission {formatMoney(t.commission)}</strong> · your proceeds {formatMoney(t.proceeds)}
            </p>
          ))}
          <Table>
            <thead><tr><Th>Booking</Th><Th>Date</Th><Th>Value</Th><Th>Base</Th><Th>Rate</Th><Th>Commission</Th></tr></thead>
            <tbody>
              {(statement.data?.lines ?? []).map((l) => (
                <tr key={`${l.reference}-${l.kind}`}>
                  <Td className="font-mono">{l.reference}</Td>
                  <Td>{l.date}</Td>
                  <Td>{formatMoney(l.gross)}</Td>
                  <Td>{formatMoney(l.base)}</Td>
                  <Td>{l.rate_bp / 100}%</Td>
                  <Td>{l.kind === "reversal" ? "−" : ""}{formatMoney(l.commission)}</Td>
                </tr>
              ))}
            </tbody>
          </Table>
          {statement.data && statement.data.lines.length === 0 ? <p className="px-5 py-4 text-sm text-muted">No completed marketplace stays this month.</p> : null}
        </Card>
      ) : null}
    </>
  );
}
