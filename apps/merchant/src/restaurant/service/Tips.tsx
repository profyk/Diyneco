"use client";

import { formatDate, formatMoney, formatTime, ok, toAmountInput } from "@diyneco/api-client";
import { Button, Card, CardHeader, Dialog, EmptyState, ErrorNotice, Field, Select, Skeleton, Table, Td, Th } from "@diyneco/shared-ui";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { useAction } from "../../common";
import { useSession } from "../../session";
import { AmountField, minor, type Outlet } from "../shared";

const WHAT: Record<string, string> = {
  earned: "Earned on a bill",
  reversed: "Payment reversed",
  share_out: "Shared with colleagues",
  share_in: "Received from a colleague",
  paid_out: "Paid out",
};

/** Each person's tips: earned, shared, paid out and still owed. Never part of the sales. */
export function Tips({ outlet }: { outlet: Outlet }) {
  const { api, can } = useSession();
  const [sharing, setSharing] = useState<string | null>(null);
  const [paying, setPaying] = useState<string | null>(null);
  const manager = can("service.manage");
  const q = useQuery({
    queryKey: ["tips", outlet.id],
    queryFn: () => ok(api.GET("/api/v1/outlets/{outlet_id}/tips", { params: { path: { outlet_id: outlet.id } } })),
  });
  if (q.isLoading) return <Skeleton className="h-40" />;
  const people = q.data?.people ?? [];
  const person = people.find((p) => p.user.id === (sharing ?? paying));
  return (
    <section className="grid gap-4">
      <ErrorNotice error={q.error} />
      {q.data && !people.length ? <EmptyState title="No tips yet" body="Tips taken with a payment appear here under the waiter who served the table." /> : null}
      {people.length ? (
        <Card>
          <Table>
            <thead>
              <tr><Th>Name</Th><Th className="text-right">Earned</Th><Th className="text-right">Shared</Th><Th className="text-right">Paid out</Th><Th className="text-right">Owed</Th><Th /></tr>
            </thead>
            <tbody>
              {people.map((p) => (
                <tr key={p.user.id}>
                  <Td>{p.user.name}</Td>
                  <Td className="text-right tabular-nums">{formatMoney(p.earned)}</Td>
                  <Td className="text-right tabular-nums">{formatMoney(p.shared)}</Td>
                  <Td className="text-right tabular-nums">{formatMoney(p.paid_out)}</Td>
                  <Td className="text-right font-semibold tabular-nums">{formatMoney(p.owed)}</Td>
                  <Td>
                    {p.owed.amount_minor > 0 ? (
                      <div className="flex justify-end gap-2">
                        <Button variant="secondary" onClick={() => setSharing(p.user.id)}>Share</Button>
                        {manager ? <Button onClick={() => setPaying(p.user.id)}>Pay out</Button> : null}
                      </div>
                    ) : null}
                  </Td>
                </tr>
              ))}
            </tbody>
          </Table>
        </Card>
      ) : null}
      {q.data?.entries.length ? (
        <Card>
          <CardHeader title="Latest" />
          <ul className="grid gap-1 p-4 text-sm">
            {q.data.entries.map((e, n) => (
              <li key={n} className="flex flex-wrap justify-between gap-2">
                <span>{formatDate(e.at)} {formatTime(e.at)} · {e.user.name} · {WHAT[e.kind]}{e.source === "service" ? " (included service)" : ""}{e.paid_by ? ` (${e.paid_by === "till" ? "cash from the till" : "with the salary"})` : ""}{e.note ? `: ${e.note}` : ""}</span>
                <span className="tabular-nums">{formatMoney(e.amount)}</span>
              </li>
            ))}
          </ul>
        </Card>
      ) : null}
      {sharing && person ? <Share outlet={outlet} person={person} onClose={() => setSharing(null)} /> : null}
      {paying && person ? <PayOut outlet={outlet} person={person} onClose={() => setPaying(null)} /> : null}
    </section>
  );
}

type Person = { user: { id: string; name: string }; owed: { amount_minor: number; currency: string } };

function Share({ outlet, person, onClose }: { outlet: Outlet; person: Person; onClose: () => void }) {
  const { api } = useSession();
  const cur = person.owed.currency;
  const team = useQuery({ queryKey: ["service-team"], queryFn: () => ok(api.GET("/api/v1/service/team")) });
  const others = (team.data?.data ?? []).filter((u) => u.id !== person.user.id);
  const [amounts, setAmounts] = useState<Record<string, string>>({});
  const shares = others.flatMap((u) => {
    const amount = minor(amounts[u.id] ?? "", cur);
    return amount?.amount_minor ? [{ user_id: u.id, amount }] : [];
  });
  const total = shares.reduce((n, s) => n + s.amount.amount_minor, 0);
  const run = useAction(
    () => ok(api.POST("/api/v1/outlets/{outlet_id}/tips/share", { params: { path: { outlet_id: outlet.id } }, body: { from_user_id: person.user.id, shares } })),
    { success: "Tips shared.", onDone: onClose },
  );
  return (
    <Dialog open onClose={onClose} title={`Share ${person.user.name}'s tips`} description={`${formatMoney(person.owed)} can be shared.`} footer={<Button disabled={!total || total > person.owed.amount_minor || run.isPending} onClick={() => run.mutate(undefined)}>Share {formatMoney({ amount_minor: total, currency: cur })}</Button>}>
      <div className="grid gap-3 sm:grid-cols-2">
        {others.map((u) => (
          <AmountField key={u.id} label={u.name} currency={cur} value={amounts[u.id] ?? ""} onChange={(v) => setAmounts({ ...amounts, [u.id]: v })} />
        ))}
      </div>
      <ErrorNotice error={team.error ?? run.error} />
    </Dialog>
  );
}

function PayOut({ outlet, person, onClose }: { outlet: Outlet; person: Person; onClose: () => void }) {
  const { api } = useSession();
  const cur = person.owed.currency;
  const tills = useQuery({
    queryKey: ["tills", outlet.id],
    queryFn: () => ok(api.GET("/api/v1/outlets/{outlet_id}/tills", { params: { path: { outlet_id: outlet.id } } })),
  });
  const open = (tills.data?.data ?? []).filter((s) => s.status === "open");
  const [from, setFrom] = useState("payroll");
  const [amount, setAmount] = useState(toAmountInput(person.owed));
  const value = minor(amount, cur);
  const run = useAction(
    () =>
      ok(
        api.POST("/api/v1/outlets/{outlet_id}/tips/payouts", {
          params: { path: { outlet_id: outlet.id } },
          body: { user_id: person.user.id, amount: value!, paid_by: from === "payroll" ? "payroll" : "till", shift_id: from === "payroll" ? null : from },
        }),
      ),
    { success: "Tips paid out.", onDone: onClose },
  );
  return (
    <Dialog open size="sm" onClose={onClose} title={`Pay out ${person.user.name}'s tips`} footer={<Button disabled={!value?.amount_minor || run.isPending} onClick={() => run.mutate(undefined)}>Record payout</Button>}>
      <div className="grid gap-3">
        <Field label="Paid from">
          {(p) => (
            <Select {...p} value={from} onChange={(e) => setFrom(e.target.value)}>
              <option value="payroll">With the salary</option>
              {open.map((s) => <option key={s.id} value={s.id}>Cash from {s.user.name}&apos;s till</option>)}
            </Select>
          )}
        </Field>
        <AmountField label="Amount" currency={cur} value={amount} onChange={setAmount} />
        <ErrorNotice error={tills.error ?? run.error} />
      </div>
    </Dialog>
  );
}
