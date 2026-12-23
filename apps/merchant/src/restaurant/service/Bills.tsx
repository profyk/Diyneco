"use client";

import { elapsed, formatMoney, ok } from "@diyneco/api-client";
import { Badge, Button, Dialog, EmptyState, ErrorNotice, Field, Input, Select, Skeleton } from "@diyneco/shared-ui";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { useAction } from "../../common";
import { useSession } from "../../session";
import type { Check, Outlet } from "../shared";
import { BillDialog } from "./BillDialog";

/** Open bills and bar tabs, and the ones closed this service. */
export function Bills({ outlet }: { outlet: Outlet }) {
  const { api } = useSession();
  const [closed, setClosed] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  const [adding, setAdding] = useState<"table" | "tab" | null>(null);
  const q = useQuery({
    queryKey: ["checks", outlet.id, closed],
    refetchInterval: 15_000,
    queryFn: () => ok(api.GET("/api/v1/outlets/{outlet_id}/checks", { params: { path: { outlet_id: outlet.id }, query: { closed } } })),
  });
  const rows = q.data?.data ?? [];
  return (
    <section className="grid gap-4">
      <div className="flex flex-wrap items-center gap-2">
        <Button onClick={() => setAdding("table")}>New table bill</Button>
        <Button variant="secondary" onClick={() => setAdding("tab")}>New bar tab</Button>
        <Button variant="ghost" className="ml-auto" aria-pressed={closed} onClick={() => setClosed(!closed)}>{closed ? "Show open bills" : "Show closed bills"}</Button>
      </div>
      <ErrorNotice error={q.error} />
      {q.isLoading ? <Skeleton className="h-40" /> : null}
      {q.data && !rows.length ? <EmptyState title={closed ? "No bills closed yet" : "No open bills"} body={closed ? "Bills closed in the last 18 hours appear here." : "Open a bill for a table, or a tab at the bar."} /> : null}
      <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
        {rows.map((c) => (
          <li key={c.id}>
            <button type="button" onClick={() => setOpen(c.id)} className="grid w-full gap-2 rounded-card border border-line bg-surface p-4 text-left hover:border-blue">
              <span className="flex items-center justify-between gap-2">
                <span className="font-display text-lg font-semibold">{billName(c)}</span>
                <BillState check={c} />
              </span>
              <span className="text-sm text-muted">#{c.number} · {c.covers} {c.covers === 1 ? "guest" : "guests"} · {c.server.name}{c.status === "open" ? ` · ${elapsed(c.opened_at)}` : ""}</span>
              <span className="flex justify-between text-sm">
                <span>Total {formatMoney(c.total)}</span>
                {c.status === "open" ? <strong>Owed {formatMoney(c.due)}</strong> : null}
              </span>
            </button>
          </li>
        ))}
      </ul>
      {adding ? <NewBill outlet={outlet} kind={adding} onClose={() => setAdding(null)} onOpened={(id) => { setAdding(null); setOpen(id); }} /> : null}
      {open ? <BillDialog id={open} outlet={outlet} onClose={() => setOpen(null)} /> : null}
    </section>
  );
}

export function billName(c: Check): string {
  return c.table ? `Table ${c.table.label}` : (c.label ?? "Tab");
}

function BillState({ check: c }: { check: Check }) {
  if (c.status !== "open") return <Badge tone={c.status === "paid" ? "good" : "crit"}>{c.status === "paid" ? "Paid" : "Voided"}</Badge>;
  if (c.bill_requested_at) return <Badge tone="warn">Asked for the bill</Badge>;
  if (c.items.some((i) => i.by_guest && i.status === "new")) return <Badge tone="warn">Phone order to confirm</Badge>;
  if (c.items.some((i) => i.status === "ready")) return <Badge tone="good">Ready to serve</Badge>;
  if (c.items.some((i) => i.status === "new")) return <Badge tone="warn">Not sent</Badge>;
  return <Badge tone="info">Open</Badge>;
}

function NewBill({ outlet, kind, onClose, onOpened }: { outlet: Outlet; kind: "table" | "tab"; onClose: () => void; onOpened: (id: string) => void }) {
  const { api } = useSession();
  const tables = outlet.resources ?? [];
  const [table, setTable] = useState(tables[0]?.id ?? "");
  const [label, setLabel] = useState("");
  const [covers, setCovers] = useState("");
  const create = useAction(
    () =>
      ok(
        api.POST("/api/v1/outlets/{outlet_id}/checks", {
          params: { path: { outlet_id: outlet.id } },
          body: { resource_id: kind === "table" ? table : null, label: kind === "tab" ? label.trim() : null, covers: covers ? Number(covers) : null },
        }),
      ),
    { onDone: (c) => onOpened(c.id) },
  );
  return (
    <Dialog
      open
      size="sm"
      onClose={onClose}
      title={kind === "table" ? "New table bill" : "New bar tab"}
      footer={<Button disabled={create.isPending || (kind === "table" ? !table : !label.trim())} onClick={() => create.mutate(undefined)}>Open</Button>}
    >
      <div className="grid gap-3">
        {kind === "table" ? (
          <Field label="Table">
            {(p) => (
              <Select {...p} value={table} onChange={(e) => setTable(e.target.value)}>
                {tables.map((r) => (
                  <option key={r.id} value={r.id}>{r.label}</option>
                ))}
              </Select>
            )}
          </Field>
        ) : (
          <Field label="Name on the tab">{(p) => <Input {...p} autoFocus maxLength={60} value={label} onChange={(e) => setLabel(e.target.value)} />}</Field>
        )}
        <Field label="Guests" hint={kind === "table" ? "Leave empty to use the seated party's size." : undefined}>
          {(p) => <Input {...p} type="number" min={1} max={1000} value={covers} onChange={(e) => setCovers(e.target.value)} />}
        </Field>
        <ErrorNotice error={create.error} />
      </div>
    </Dialog>
  );
}
