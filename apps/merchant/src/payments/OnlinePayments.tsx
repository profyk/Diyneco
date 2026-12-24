"use client";

import { type components, formatDate, formatMoney, formatTime, ok, parseAmount, toAmountInput } from "@diyneco/api-client";
import { Badge, Button, Card, CardHeader, Dialog, EmptyState, ErrorNotice, Field, Input, Select, Skeleton, Table, Td, Textarea, Th } from "@diyneco/shared-ui";
import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";

import { useAction } from "../common";
import { useSession } from "../session";

type Payment = components["schemas"]["OnlinePaymentOut"];
type Refund = components["schemas"]["OnlineRefundOut"];
type Tone = "neutral" | "info" | "good" | "warn" | "crit";

const PAYMENT: Record<Payment["status"], [string, Tone]> = {
  pending: ["Waiting", "info"],
  succeeded: ["Paid", "good"],
  failed: ["Not paid", "crit"],
  cancelled: ["Replaced", "neutral"],
  expired: ["Expired", "neutral"],
};
const REFUND: Record<Refund["status"], [string, Tone]> = {
  requested: ["Needs approval", "warn"],
  declined: ["Declined", "neutral"],
  queued: ["Sending", "info"],
  sent: ["With the provider", "info"],
  succeeded: ["Paid back", "good"],
  failed: ["Failed", "crit"],
};
const KIND: Record<Refund["kind"], string> = { not_needed: "Automatic: bill already settled", booking: "Automatic: booking", staff: "Asked by staff" };

const sum = (a: Payment["applied"], b: Payment["applied"]) => ({ amount_minor: a.amount_minor + b.amount_minor, currency: a.currency });

/** Payments guests made on their phones, and money going back (D121). */
export function OnlinePayments() {
  const { api, can } = useSession();
  const [status, setStatus] = useState<Payment["status"] | "">("");
  const [refunding, setRefunding] = useState<Payment | null>(null);
  const q = useInfiniteQuery({
    queryKey: ["online-payments", status],
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam }) => ok(api.GET("/api/v1/online-payments", { params: { query: { status: status || undefined, cursor: pageParam, limit: 50 } } })),
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  });
  const rows = q.data?.pages.flatMap((p) => p.data) ?? [];
  return (
    <div className="grid gap-6">
      <RefundQueue />
      <Card>
        <CardHeader
          title="Payments on guests' phones"
          description="Counted only when the payment provider confirms them. The money is in your own account there."
          actions={
            <Select aria-label="Status" value={status} onChange={(e) => setStatus(e.target.value as typeof status)}>
              <option value="">All</option>
              {Object.entries(PAYMENT).map(([k, [text]]) => (
                <option key={k} value={k}>
                  {text}
                </option>
              ))}
            </Select>
          }
        />
        <ErrorNotice error={q.error} />
        {q.isLoading ? (
          <Skeleton className="m-5 h-10" />
        ) : !rows.length ? (
          <EmptyState
            title="No online payments yet"
            body={can("integrations.manage") ? <Link className="text-blue hover:underline" href="/settings?tab=online">Set up online payments</Link> : "They appear here once guests pay on their phones."}
          />
        ) : (
          <Table>
            <thead>
              <tr>
                <Th>When</Th>
                <Th>For</Th>
                <Th>Guest</Th>
                <Th className="text-right">On the bill</Th>
                <Th className="text-right">Tip</Th>
                <Th>Status</Th>
                <Th />
              </tr>
            </thead>
            <tbody>
              {rows.map((p) => (
                <tr key={p.id}>
                  <Td className="whitespace-nowrap text-muted">
                    {formatDate(p.created_at)} {formatTime(p.created_at)}
                  </Td>
                  <Td>{p.stay_id ? <Link className="text-blue hover:underline" href={`/stays/${p.stay_id}`}>{p.reference}</Link> : p.reference}</Td>
                  <Td>{p.guest}</Td>
                  <Td className="text-right tabular-nums">{formatMoney(p.status === "succeeded" ? p.applied : p.amount)}</Td>
                  <Td className="text-right tabular-nums text-teal">{(p.status === "succeeded" ? p.tip_applied : p.tip).amount_minor ? formatMoney(p.status === "succeeded" ? p.tip_applied : p.tip) : "–"}</Td>
                  <Td>
                    <span className="flex flex-wrap gap-1">
                      <Badge tone={PAYMENT[p.status][1]}>{PAYMENT[p.status][0]}</Badge>
                      {p.test_mode ? <Badge tone="warn">Test</Badge> : null}
                    </span>
                  </Td>
                  <Td className="text-right">
                    {can("folio.adjust.request") && p.refundable.amount_minor ? (
                      <Button size="sm" variant="ghost" onClick={() => setRefunding(p)}>
                        Refund
                      </Button>
                    ) : null}
                  </Td>
                </tr>
              ))}
            </tbody>
          </Table>
        )}
        {q.hasNextPage ? (
          <div className="p-4 text-center">
            <Button variant="secondary" loading={q.isFetchingNextPage} onClick={() => void q.fetchNextPage()}>
              Show more
            </Button>
          </div>
        ) : null}
      </Card>
      {refunding ? <RefundDialog payment={refunding} onClose={() => setRefunding(null)} /> : null}
    </div>
  );
}

function RefundDialog({ payment: p, onClose }: { payment: Payment; onClose: () => void }) {
  const { api } = useSession();
  const whole = p.purpose === "restaurant";
  const [amount, setAmount] = useState(toAmountInput(p.refundable));
  const [reason, setReason] = useState("");
  const typed = parseAmount(amount, p.refundable.currency);
  const value = whole ? p.refundable : typed === null ? null : { amount_minor: typed, currency: p.refundable.currency };
  const good = value !== null && value.amount_minor > 0 && value.amount_minor <= p.refundable.amount_minor;
  const ask = useAction(
    () => ok(api.POST("/api/v1/online-payments/{payment_id}/refunds", { params: { path: { payment_id: p.id } }, body: { amount: value, reason: reason.trim() } })),
    { success: "Sent for approval. Someone else has to approve it.", onDone: onClose },
  );
  return (
    <Dialog
      open
      onClose={onClose}
      title={`Refund ${p.guest}`}
      description="Another person approves it with their PIN. The money then goes back the way it came."
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button disabled={!good || reason.trim().length < 3} loading={ask.isPending} onClick={() => ask.mutate(undefined)}>
            Ask for approval
          </Button>
        </>
      }
    >
      <div className="grid gap-4">
        {whole ? (
          <p className="text-sm text-muted">
            The whole payment of {formatMoney(sum(p.applied, p.tip_applied))} goes back, tip included, and the bill opens again so you can correct it.
          </p>
        ) : (
          <Field label={`Amount (up to ${formatMoney(p.refundable)})`} hint="It goes back on the room's bill as still to pay. If it should not be paid at all, correct the charge too.">
            {(f) => <Input {...f} inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} />}
          </Field>
        )}
        <Field label="Reason">
          {(f) => <Textarea {...f} rows={2} maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)} />}
        </Field>
        <ErrorNotice error={ask.error} />
      </div>
    </Dialog>
  );
}

/** Refunds, those that need a person first. `waiting` shows only what needs a decision. */
export function RefundQueue({ waiting = false }: { waiting?: boolean }) {
  const { api, can } = useSession();
  const q = useQuery({ queryKey: ["online-refunds"], queryFn: () => ok(api.GET("/api/v1/online-payments/refunds")), enabled: can("payments.read") });
  const decide = useAction(
    ({ id, approve }: { id: string; approve: boolean }) =>
      ok(api.POST("/api/v1/online-payments/refunds/{refund_id}/decision", { params: { path: { refund_id: id } }, body: { approve } })),
    { success: (r) => (r.status === "declined" ? "Refund declined." : "Approved. The money is on its way back.") },
  );
  const retry = useAction((id: string) => ok(api.POST("/api/v1/online-payments/refunds/{refund_id}/retry", { params: { path: { refund_id: id } } })), {
    success: "Trying again.",
  });
  const rows = (q.data?.data ?? []).filter((r) => !waiting || r.status === "requested" || r.status === "failed");
  if (!rows.length) return q.error ? <ErrorNotice error={q.error} /> : null;
  return (
    <Card>
      <CardHeader title="Refunds" description="Two people are always involved: you cannot approve a refund you asked for." />
      <ErrorNotice error={decide.error ?? retry.error} />
      <Table>
        <thead>
          <tr>
            <Th>When</Th>
            <Th>For</Th>
            <Th>Why</Th>
            <Th className="text-right">Amount</Th>
            <Th>Status</Th>
            <Th />
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.id}>
              <Td className="whitespace-nowrap text-muted">
                {formatDate(r.created_at)} {formatTime(r.created_at)}
              </Td>
              <Td>{r.purpose === "booking" ? `Booking ${r.reference}` : r.reference}</Td>
              <Td className="max-w-72">
                {r.reason}
                <span className="block text-xs text-muted">
                  {r.requested_by ? `Asked by ${r.requested_by}` : KIND[r.kind]}
                  {r.decided_by ? ` · decided by ${r.decided_by}` : ""}
                </span>
                {r.problem ? <span className="block text-xs text-crit">{r.problem}</span> : null}
              </Td>
              <Td className="text-right tabular-nums">{formatMoney(r.amount)}</Td>
              <Td>
                <span className="flex flex-wrap gap-1">
                  <Badge tone={REFUND[r.status][1]}>{REFUND[r.status][0]}</Badge>
                  {r.test_mode ? <Badge tone="warn">Test</Badge> : null}
                </span>
              </Td>
              <Td className="whitespace-nowrap text-right">
                {!can("folio.adjust.approve") ? null : r.status === "failed" ? (
                  <Button size="sm" loading={retry.isPending} onClick={() => retry.mutate(r.id)}>
                    Try again
                  </Button>
                ) : r.status !== "requested" ? null : r.asked_by_me ? (
                  <span className="text-xs text-muted">Needs another manager</span>
                ) : (
                  <span className="flex justify-end gap-2">
                    <Button size="sm" variant="secondary" onClick={() => decide.mutate({ id: r.id, approve: false })}>
                      Decline
                    </Button>
                    <Button size="sm" loading={decide.isPending} onClick={() => decide.mutate({ id: r.id, approve: true })}>
                      Approve
                    </Button>
                  </span>
                )}
              </Td>
            </tr>
          ))}
        </tbody>
      </Table>
    </Card>
  );
}
