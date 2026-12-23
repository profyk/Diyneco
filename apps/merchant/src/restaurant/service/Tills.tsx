"use client";

import { type components, formatDate, formatMoney, formatTime, ok } from "@diyneco/api-client";
import { Badge, Button, Card, CardHeader, Dialog, EmptyState, ErrorNotice, Field, Input, Select, Skeleton } from "@diyneco/shared-ui";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { useAction } from "../../common";
import { useCurrency, useSession } from "../../session";
import { AmountField, minor, type Outlet, type Shift } from "../shared";

type Kind = components["schemas"]["MovementIn"]["kind"];
const KINDS: [Kind, string][] = [
  ["paid_out", "Paid out (petty cash)"],
  ["safe_drop", "Moved to the safe"],
  ["paid_in", "Added to the till"],
];
const MOVED: Record<string, string> = { ...Object.fromEntries(KINDS), tip_payout: "Tips paid out" };

/** Tills and cash-up. The count is blind: what the till should hold shows after it is counted. */
export function Tills({ outlet }: { outlet: Outlet }) {
  const { api, state } = useSession();
  const me = state.status === "signed-in" ? state.me : null;
  const [open, setOpen] = useState(false);
  const q = useQuery({
    queryKey: ["tills", outlet.id],
    queryFn: () => ok(api.GET("/api/v1/outlets/{outlet_id}/tills", { params: { path: { outlet_id: outlet.id } } })),
  });
  const rows = q.data?.data ?? [];
  const mine = rows.some((s) => s.status === "open" && s.user.id === me?.user?.id);
  return (
    <section className="grid gap-4">
      <div className="flex flex-wrap items-center gap-3">
        {q.data && !mine ? <Button onClick={() => setOpen(true)}>Open my till</Button> : null}
        <p className="text-sm text-muted">Everyone who takes money has their own till. Count it at the end of the shift; a manager approves it.</p>
      </div>
      <ErrorNotice error={q.error} />
      {q.isLoading ? <Skeleton className="h-40" /> : null}
      {q.data && !rows.length ? <EmptyState title="No tills yet" body="Open one before you take the first payment." /> : null}
      <div className="grid gap-4 lg:grid-cols-2">{rows.map((s) => <Till key={s.id} shift={s} mine={s.user.id === me?.user?.id} />)}</div>
      {open ? <OpenTill outlet={outlet} onClose={() => setOpen(false)} /> : null}
    </section>
  );
}

function Till({ shift: s, mine }: { shift: Shift; mine: boolean }) {
  const { can } = useSession();
  const [doing, setDoing] = useState<"move" | "count" | "approve" | null>(null);
  const manager = can("service.manage");
  const off = Boolean(s.cash_difference?.amount_minor || s.card_difference?.amount_minor);
  const rows: [string, string | null][] = [
    ["Opening float", formatMoney(s.float)],
    ["Cash expected", s.expected_cash && formatMoney(s.expected_cash)],
    ["Cash counted", s.counted_cash && formatMoney(s.counted_cash)],
    ["Cash difference", s.cash_difference && formatMoney(s.cash_difference)],
    ["Card slips expected", s.expected_card && formatMoney(s.expected_card)],
    ["Card slips counted", s.counted_card && formatMoney(s.counted_card)],
    ["Card difference", s.card_difference && formatMoney(s.card_difference)],
    ["Of which tips", s.tips && formatMoney(s.tips)],
  ];
  return (
    <Card>
      <CardHeader
        title={`${s.user.name}${mine ? " (you)" : ""}`}
        description={`${formatDate(s.opened_at)}, from ${formatTime(s.opened_at)}`}
        actions={<Badge tone={s.status === "open" ? "info" : s.status === "approved" ? "good" : off ? "crit" : "warn"}>{s.status === "open" ? "Open" : s.status === "approved" ? "Approved" : "Waiting for approval"}</Badge>}
      />
      <div className="grid gap-3 p-4">
        <dl className="grid grid-cols-2 gap-1 text-sm">
          {rows.filter(([, v]) => v).map(([k, v]) => (
            <div key={k} className="contents">
              <dt className="text-muted">{k}</dt>
              <dd className="text-right tabular-nums">{v}</dd>
            </div>
          ))}
        </dl>
        {s.movements.length ? (
          <ul className="border-t border-line pt-2 text-sm">
            {s.movements.map((m, n) => (
              <li key={n} className="flex justify-between gap-2"><span>{MOVED[m.kind]}: {m.reason}</span><span className="tabular-nums">{formatMoney(m.amount)}</span></li>
            ))}
          </ul>
        ) : null}
        {s.note ? <p className="text-sm">Note: {s.note}</p> : null}
        {s.approved_by ? <p className="text-sm text-muted">Approved by {s.approved_by}{s.approval_note ? `: ${s.approval_note}` : ""}</p> : null}
        <div className="flex flex-wrap gap-2">
          {s.status === "open" && (mine || manager) ? (
            <>
              <Button variant="secondary" onClick={() => setDoing("move")}>Move cash</Button>
              <Button onClick={() => setDoing("count")}>Cash up</Button>
            </>
          ) : null}
          {s.status === "counted" && manager && !mine ? <Button onClick={() => setDoing("approve")}>Approve</Button> : null}
          {s.status === "counted" && manager && mine ? <p className="text-sm text-muted">Another manager has to approve your till.</p> : null}
        </div>
      </div>
      {doing === "move" ? <MoveCash shift={s} onClose={() => setDoing(null)} /> : null}
      {doing === "count" ? <CountTill shift={s} onClose={() => setDoing(null)} /> : null}
      {doing === "approve" ? <Approve shift={s} off={off} onClose={() => setDoing(null)} /> : null}
    </Card>
  );
}

function OpenTill({ outlet, onClose }: { outlet: Outlet; onClose: () => void }) {
  const { api } = useSession();
  const currency = useCurrency();
  const [float, setFloat] = useState("0");
  const amount = minor(float, currency);
  const run = useAction(
    () => ok(api.POST("/api/v1/outlets/{outlet_id}/tills", { params: { path: { outlet_id: outlet.id } }, body: { float: amount! } })),
    { success: "Till open.", onDone: onClose },
  );
  return (
    <Dialog open size="sm" onClose={onClose} title="Open my till" footer={<Button disabled={!amount || run.isPending} onClick={() => run.mutate(undefined)}>Open till</Button>}>
      <AmountField label="Cash in the till now" currency={currency} value={float} onChange={setFloat} autoFocus />
      <ErrorNotice error={run.error} />
    </Dialog>
  );
}

function MoveCash({ shift, onClose }: { shift: Shift; onClose: () => void }) {
  const { api } = useSession();
  const cur = shift.float.currency;
  const [kind, setKind] = useState<Kind>("paid_out");
  const [amount, setAmount] = useState("");
  const [reason, setReason] = useState("");
  const value = minor(amount, cur);
  const run = useAction(
    () => ok(api.POST("/api/v1/tills/{shift_id}/movements", { params: { path: { shift_id: shift.id } }, body: { kind, amount: value!, reason } })),
    { success: "Recorded.", onDone: onClose },
  );
  return (
    <Dialog open size="sm" onClose={onClose} title="Move cash" footer={<Button disabled={!value?.amount_minor || reason.trim().length < 2 || run.isPending} onClick={() => run.mutate(undefined)}>Record</Button>}>
      <div className="grid gap-3">
        <Field label="What happened">
          {(p) => <Select {...p} value={kind} onChange={(e) => setKind(e.target.value as Kind)}>{KINDS.map(([k, text]) => <option key={k} value={k}>{text}</option>)}</Select>}
        </Field>
        <AmountField label="Amount" currency={cur} value={amount} onChange={setAmount} />
        <Field label="Reason">{(p) => <Input {...p} maxLength={200} value={reason} onChange={(e) => setReason(e.target.value)} />}</Field>
        <ErrorNotice error={run.error} />
      </div>
    </Dialog>
  );
}

function CountTill({ shift, onClose }: { shift: Shift; onClose: () => void }) {
  const { api } = useSession();
  const cur = shift.float.currency;
  const [cash, setCash] = useState("");
  const [card, setCard] = useState("");
  const [note, setNote] = useState("");
  const a = minor(cash, cur);
  const b = minor(card, cur);
  const run = useAction(
    () => ok(api.POST("/api/v1/tills/{shift_id}/count", { params: { path: { shift_id: shift.id } }, body: { counted_cash: a!, counted_card: b!, note: note.trim() || null } })),
    {
      success: (s) => (s.cash_difference?.amount_minor || s.card_difference?.amount_minor ? "Counted. There is a difference for the manager to look at." : "Counted. The till balances."),
      onDone: onClose,
    },
  );
  return (
    <Dialog open size="sm" onClose={onClose} title={`Cash up: ${shift.user.name}`} description="Count everything in the till, the float included. This closes the till." footer={<Button disabled={!a || !b || run.isPending} onClick={() => run.mutate(undefined)}>Close till</Button>}>
      <div className="grid gap-3">
        <AmountField label="Cash counted" currency={cur} value={cash} onChange={setCash} autoFocus />
        <AmountField label="Total of the card slips" currency={cur} value={card} onChange={setCard} />
        <Field label="Note for the manager">{(p) => <Input {...p} maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} />}</Field>
        <ErrorNotice error={run.error} />
      </div>
    </Dialog>
  );
}

function Approve({ shift, off, onClose }: { shift: Shift; off: boolean; onClose: () => void }) {
  const { api } = useSession();
  const [note, setNote] = useState("");
  const run = useAction(
    () => ok(api.POST("/api/v1/tills/{shift_id}/approve", { params: { path: { shift_id: shift.id } }, body: { note: note.trim() || null } })),
    { success: "Till approved.", onDone: onClose },
  );
  return (
    <Dialog open size="sm" onClose={onClose} title={`Approve ${shift.user.name}'s till`} description={off ? "This till does not balance. Say how it was resolved." : "This till balances."} footer={<Button disabled={(off && !note.trim()) || run.isPending} onClick={() => run.mutate(undefined)}>Approve till</Button>}>
      <Field label="Note">{(p) => <Input {...p} maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} />}</Field>
      <ErrorNotice error={run.error} />
    </Dialog>
  );
}
