"use client";

import { ApiError, type components, formatMoney, ok } from "@diyneco/api-client";
import { Badge, Button, Dialog, ErrorNotice, Field, Input, Select, Skeleton } from "@diyneco/shared-ui";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { useAction } from "../../common";
import { useSession } from "../../session";
import type { Check, Outlet } from "../shared";
import { billName } from "./Bills";
import { Order } from "./Order";
import { PayDialog } from "./PayDialog";

type Item = components["schemas"]["CheckItemOut"];

const TONE: Record<Item["status"], "neutral" | "info" | "good" | "warn" | "crit" | "teal"> = {
  new: "warn",
  sent: "info",
  preparing: "teal",
  ready: "good",
  served: "neutral",
  voided: "crit",
};

/** One bill: order, send, serve, void, move, and take payment. The server owns every amount. */
export function BillDialog({ id, outlet, onClose }: { id: string; outlet: Outlet; onClose: () => void }) {
  const { api, can } = useSession();
  const [mode, setMode] = useState<"bill" | "order" | "pay" | "move">("bill");
  const [voiding, setVoiding] = useState<Item | "bill" | null>(null);
  const [reversing, setReversing] = useState<string | null>(null);
  const [removingService, setRemovingService] = useState(false);
  const [why, setWhy] = useState("");
  const q = useQuery({
    queryKey: ["check", id],
    refetchInterval: 15_000,
    queryFn: () => ok(api.GET("/api/v1/checks/{check_id}", { params: { path: { check_id: id } } })),
  });
  const path = { params: { path: { check_id: id } } };
  const send = useAction((ofAge: boolean) => ok(api.POST("/api/v1/checks/{check_id}/send", { ...path, body: { age_confirmed: ofAge } })), { success: "Sent." });
  const service = useAction((v: { include: boolean; reason: string }) => ok(api.POST("/api/v1/checks/{check_id}/service", { ...path, body: v })), { success: "Bill updated.", onDone: () => setRemovingService(false) });
  const serve = useAction((ids: string[]) => ok(api.POST("/api/v1/checks/{check_id}/serve", { ...path, body: { item_ids: ids } })));
  const takeOff = useAction((item: Item) =>
    ok(api.POST("/api/v1/checks/{check_id}/items/{item_id}/void", { params: { path: { check_id: id, item_id: item.id } }, body: { restock: false } })),
  );
  const c = q.data;
  if (!c) {
    return (
      <Dialog open onClose={onClose} title="Bill">
        {q.error ? <ErrorNotice error={q.error} /> : <Skeleton className="h-40" />}
      </Dialog>
    );
  }
  if (mode === "order") return <Order check={c} onClose={() => setMode("bill")} />;
  if (mode === "pay") return <PayDialog check={c} onClose={() => setMode("bill")} />;
  const live = c.items.filter((i) => i.status !== "voided");
  const ready = live.filter((i) => i.status === "ready").map((i) => i.id);
  const unsent = live.some((i) => i.status === "new");
  const isOpen = c.status === "open";
  return (
    <>
      <Dialog
        open
        size="lg"
        onClose={onClose}
        title={`${billName(c)} · bill #${c.number}`}
        description={`${c.covers} ${c.covers === 1 ? "guest" : "guests"}, served by ${c.server.name}`}
        footer={
          isOpen ? (
            <div className="flex w-full flex-wrap gap-2">
              <Button variant="secondary" onClick={() => setMode("order")}>Add items</Button>
              {unsent ? <Button disabled={send.isPending} onClick={() => send.mutate(false)}>Send to kitchen and bar</Button> : null}
              {ready.length ? <Button variant="success" disabled={serve.isPending} onClick={() => serve.mutate(ready)}>Served what is ready</Button> : null}
              <Button variant="ghost" onClick={() => setMode("move")}>Move or hand over</Button>
              <Button variant="ghost" onClick={() => setVoiding("bill")}>Void bill</Button>
              <Button className="ml-auto" disabled={!c.due.amount_minor || unsent} onClick={() => setMode("pay")}>Pay {formatMoney(c.due)}</Button>
            </div>
          ) : undefined
        }
      >
        <div className="grid gap-4">
          {isOpen && c.bill_requested_at ? <p role="status" className="rounded-lg bg-warn-bg px-3 py-2 text-sm text-warn">The guests asked for the bill{c.tip_offer ? ` and offered a tip of ${formatMoney(c.tip_offer)}` : ""}.</p> : null}
          {live.some((i) => i.by_guest && i.status === "new") ? <p role="status" className="rounded-lg bg-warn-bg px-3 py-2 text-sm text-warn">Guests ordered from their phone. Check the items with them, then send.</p> : null}
          {needsAgeCheck(send.error) ? (
            <div className="flex flex-wrap items-center gap-3 rounded-lg bg-warn-bg px-3 py-2 text-sm text-warn">
              <span className="flex-1">There is alcohol on this order. Check that everyone drinking is of legal age.</span>
              <Button disabled={send.isPending} onClick={() => send.mutate(true)}>Checked, send</Button>
            </div>
          ) : null}
          {c.void_reason ? <p className="text-sm text-crit">Voided: {c.void_reason}</p> : null}
          {live.length === 0 ? <p className="text-sm text-muted">Nothing ordered yet.</p> : null}
          <ul className="divide-y divide-line">
            {c.items.map((i) => (
              <li key={i.id} className={`flex flex-wrap items-center gap-3 py-2 text-sm ${i.status === "voided" ? "text-muted line-through" : ""}`}>
                <span className="w-8 tabular-nums">{i.quantity}×</span>
                <span className="min-w-40 flex-1">
                  {i.name}
                  <span className="block text-xs text-muted">
                    {[i.by_guest ? "ordered on a phone" : "", i.course > 1 ? `course ${i.course}` : "", ...i.modifiers.map((m) => String(m.name)), i.note ?? "", i.void_reason ?? ""].filter(Boolean).join(" · ")}
                  </span>
                </span>
                <Badge tone={TONE[i.status]}>{i.status === "new" ? "not sent" : i.status}</Badge>
                <span className="w-24 text-right tabular-nums">{formatMoney(i.line_total)}</span>
                {isOpen && i.status !== "voided" ? (
                  <Button
                    variant="ghost"
                    disabled={takeOff.isPending || (i.status !== "new" && !can("service.manage"))}
                    aria-label={`Take off ${i.name}`}
                    onClick={() => (i.status === "new" ? takeOff.mutate(i) : setVoiding(i))}
                  >
                    {i.status === "new" ? "Remove" : "Void"}
                  </Button>
                ) : null}
              </li>
            ))}
          </ul>
          <dl className="ml-auto grid w-64 grid-cols-2 gap-1 text-sm">
            {c.service.amount_minor ? <><dt className="text-muted">Service {c.service_bp / 100}%</dt><dd className="text-right tabular-nums">{formatMoney(c.service)}</dd></> : null}
            <dt className="text-muted">Total</dt><dd className="text-right font-semibold tabular-nums">{formatMoney(c.total)}</dd>
            <dt className="text-muted">VAT included</dt><dd className="text-right tabular-nums">{formatMoney(c.vat)}</dd>
            <dt className="text-muted">Paid</dt><dd className="text-right tabular-nums">{formatMoney(c.paid)}</dd>
            <dt className="text-muted">Owed</dt><dd className="text-right font-semibold tabular-nums">{formatMoney(c.due)}</dd>
          </dl>
          {isOpen && c.service_bp && !c.paid.amount_minor && can("service.manage") ? (
            removingService ? (
              <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); service.mutate({ include: false, reason: why.trim() }); }}>
                <Field label="Why take the service off?" className="flex-1">{(p) => <Input {...p} autoFocus maxLength={200} value={why} onChange={(e) => setWhy(e.target.value)} />}</Field>
                <Button type="submit" disabled={why.trim().length < 2 || service.isPending}>Take off</Button>
              </form>
            ) : (
              <Button variant="ghost" className="justify-self-end" onClick={() => setRemovingService(true)}>Take the service off</Button>
            )
          ) : null}
          {c.payments.length ? (
            <ul className="grid gap-1 border-t border-line pt-3 text-sm">
              {c.payments.map((p) => (
                <li key={p.id} className="flex flex-wrap items-center gap-2">
                  <span className="flex-1">
                    {p.reverses_id ? `Reversed: ${p.reason}` : { cash: "Cash", card_terminal: `Card ${p.terminal_reference ?? ""}`, room_charge: "Room charge", online: "Online" }[p.method]}
                    {p.tip.amount_minor ? ` + tip ${formatMoney(p.tip)}` : ""}
                    {p.change?.amount_minor ? ` (change ${formatMoney(p.change)})` : ""}
                  </span>
                  <span className="tabular-nums">{formatMoney(p.amount)}</span>
                  {can("service.manage") && !p.reverses_id && !p.reversed && p.method !== "room_charge" && p.method !== "online" ? (
                    <Button variant="ghost" onClick={() => setReversing(p.id)}>Reverse</Button>
                  ) : null}
                </li>
              ))}
            </ul>
          ) : null}
          <ErrorNotice error={(needsAgeCheck(send.error) ? null : send.error) ?? serve.error ?? takeOff.error ?? service.error} />
        </div>
      </Dialog>
      {mode === "move" ? <Move check={c} outlet={outlet} onClose={() => setMode("bill")} /> : null}
      {voiding ? <VoidDialog check={c} what={voiding} onClose={() => setVoiding(null)} /> : null}
      {reversing ? <Reverse check={c} paymentId={reversing} onClose={() => setReversing(null)} /> : null}
    </>
  );
}

function Move({ check, outlet, onClose }: { check: Check; outlet: Outlet; onClose: () => void }) {
  const { api } = useSession();
  const team = useQuery({ queryKey: ["service-team"], queryFn: () => ok(api.GET("/api/v1/service/team")) });
  const [table, setTable] = useState(check.table?.id ?? "");
  const [server, setServer] = useState(check.server.id);
  const [covers, setCovers] = useState(String(check.covers));
  const save = useAction(
    () =>
      ok(
        api.PATCH("/api/v1/checks/{check_id}", {
          params: { path: { check_id: check.id } },
          body: { resource_id: table && table !== check.table?.id ? table : null, server_id: server !== check.server.id ? server : null, covers: Number(covers) || null },
        }),
      ),
    { success: "Bill updated.", onDone: onClose },
  );
  return (
    <Dialog open size="sm" onClose={onClose} title="Move or hand over" footer={<Button disabled={save.isPending} onClick={() => save.mutate(undefined)}>Save</Button>}>
      <div className="grid gap-3">
        <Field label="Table">
          {(p) => (
            <Select {...p} value={table} onChange={(e) => setTable(e.target.value)}>
              {check.table ? null : <option value="">Stay at the bar</option>}
              {(outlet.resources ?? []).map((r) => <option key={r.id} value={r.id}>{r.label}</option>)}
            </Select>
          )}
        </Field>
        <Field label="Served by">
          {(p) => (
            <Select {...p} value={server} onChange={(e) => setServer(e.target.value)}>
              {(team.data?.data ?? [check.server]).map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}
            </Select>
          )}
        </Field>
        <Field label="Guests">{(p) => <Input {...p} type="number" min={1} max={1000} value={covers} onChange={(e) => setCovers(e.target.value)} />}</Field>
        <ErrorNotice error={save.error} />
      </div>
    </Dialog>
  );
}

function VoidDialog({ check, what, onClose }: { check: Check; what: Item | "bill"; onClose: () => void }) {
  const { api } = useSession();
  const [reason, setReason] = useState("");
  const [restock, setRestock] = useState(false);
  const run = useAction(
    () =>
      what === "bill"
        ? ok(api.POST("/api/v1/checks/{check_id}/void", { params: { path: { check_id: check.id } }, body: { reason, restock } }))
        : ok(api.POST("/api/v1/checks/{check_id}/items/{item_id}/void", { params: { path: { check_id: check.id, item_id: what.id } }, body: { reason, restock } })),
    { success: "Voided.", onDone: onClose },
  );
  return (
    <Dialog
      open
      size="sm"
      onClose={onClose}
      title={what === "bill" ? `Void bill #${check.number}?` : `Void ${what.quantity} × ${what.name}?`}
      description="The reason is kept in the audit log."
      footer={<Button variant="danger" disabled={reason.trim().length < 2 || run.isPending} onClick={() => run.mutate(undefined)}>Void</Button>}
    >
      <div className="grid gap-3">
        <Field label="Reason">{(p) => <Input {...p} autoFocus maxLength={200} value={reason} onChange={(e) => setReason(e.target.value)} />}</Field>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={restock} onChange={(e) => setRestock(e.target.checked)} /> Nothing was used: put the ingredients back into stock
        </label>
        <ErrorNotice error={run.error} />
      </div>
    </Dialog>
  );
}

function Reverse({ check, paymentId, onClose }: { check: Check; paymentId: string; onClose: () => void }) {
  const { api } = useSession();
  const [reason, setReason] = useState("");
  const run = useAction(
    () => ok(api.POST("/api/v1/checks/{check_id}/payments/{payment_id}/reverse", { params: { path: { check_id: check.id, payment_id: paymentId } }, body: { reason } })),
    { success: "Payment reversed. The bill is open again.", onDone: onClose },
  );
  return (
    <Dialog
      open
      size="sm"
      onClose={onClose}
      title="Reverse this payment?"
      description="Diyneco records the correction. Give the cash back, or refund the card on the terminal, yourself."
      footer={<Button variant="danger" disabled={reason.trim().length < 2 || run.isPending} onClick={() => run.mutate(undefined)}>Reverse</Button>}
    >
      <Field label="Reason">{(p) => <Input {...p} autoFocus maxLength={200} value={reason} onChange={(e) => setReason(e.target.value)} />}</Field>
      <ErrorNotice error={run.error} />
    </Dialog>
  );
}

export function needsAgeCheck(e: unknown): e is ApiError {
  return e instanceof ApiError && e.code === "AGE_CHECK_REQUIRED";
}
