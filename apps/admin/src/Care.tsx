"use client";

import { type components, formatDate, ok } from "@diyneco/api-client";
import { Badge, Button, Card, CardHeader, EmptyState, ErrorNotice, Input, PageHeader, Select, Table, Td, Th } from "@diyneco/shared-ui";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { label, useAction } from "./common";
import { useSession } from "./session";

// Customer care for Diyneco staff (D109): review reports, the support queue and feedback.

type Ticket = components["schemas"]["TicketOut"];

export function ReviewModeration() {
  const { api } = useSession();
  const list = useQuery({ queryKey: ["review-reports"], queryFn: () => ok(api.GET("/api/v1/admin/reviews/reports")) });
  const [reason, setReason] = useState<Record<string, string>>({});
  const act = useAction(
    (v: { hotel: string; review: string; action: "hide" | "restore" }) =>
      ok(api.POST("/api/v1/admin/reviews/{hotel_id}/{review_id}/moderation", { params: { path: { hotel_id: v.hotel, review_id: v.review } }, body: { action: v.action, reason: reason[v.review] || null } })),
    { success: (r) => (r.status === "hidden" ? "Review hidden." : "Review kept and reports closed.") },
  );
  const rows = list.data?.data ?? [];
  return (
    <>
      <PageHeader title="Review reports" description="Reviews reported by guests, the public or properties. Hiding needs a reason and is recorded." />
      <ErrorNotice error={list.error ?? act.error} className="mb-4" />
      {rows.length === 0 && !list.isLoading ? <EmptyState title="No open reports" body="Reported reviews appear here." /> : null}
      <div className="grid gap-4">
        {rows.map((r) => (
          <Card key={r.report_id}>
            <CardHeader title={`${r.review.title ?? "Review"} · ${r.review.overall}/10`} description={`${label(r.reason)} · reported by ${r.reporter_kind} · ${formatDate(r.created_at)}`} />
            <div className="grid gap-3 px-5 py-4 text-sm">
              <p className="whitespace-pre-line">{r.review.body ?? "(no text)"}</p>
              <Input aria-label="Reason for hiding" placeholder="Reason (needed to hide)" value={reason[r.review_id] ?? ""} onChange={(e) => setReason({ ...reason, [r.review_id]: e.target.value })} />
              <div className="flex gap-2">
                <Button variant="danger" onClick={() => act.mutate({ hotel: r.hotel_id, review: r.review_id, action: "hide" })}>Hide review</Button>
                <Button variant="secondary" onClick={() => act.mutate({ hotel: r.hotel_id, review: r.review_id, action: "restore" })}>Keep it</Button>
              </div>
            </div>
          </Card>
        ))}
      </div>
    </>
  );
}

const PRIORITY: Record<string, "crit" | "warn" | "info" | "neutral"> = { urgent: "crit", high: "warn", normal: "info", low: "neutral" };

export function SupportQueue() {
  const { api } = useSession();
  const [status, setStatus] = useState("");
  const list = useQuery({ queryKey: ["support", status], queryFn: () => ok(api.GET("/api/v1/admin/support", { params: { query: { status: status || undefined } } })) });
  const [open, setOpen] = useState<Ticket | null>(null);
  const [reply, setReply] = useState("");
  const [internal, setInternal] = useState(false);
  const load = async (id: string) => setOpen(await ok(api.GET("/api/v1/admin/support/{ticket_id}", { params: { path: { ticket_id: id } } })));
  const send = useAction(
    () => ok(api.POST("/api/v1/admin/support/{ticket_id}/messages", { params: { path: { ticket_id: open?.id ?? "" } }, body: { message: reply.trim(), internal } })),
    { success: internal ? "Note added." : "Reply sent.", onDone: (t) => { setOpen(t); setReply(""); } },
  );
  const update = useAction(
    (body: { status?: "open" | "waiting_on_requester" | "waiting_on_property" | "resolved" | "closed"; priority?: "low" | "normal" | "high" | "urgent" }) =>
      ok(api.PATCH("/api/v1/admin/support/{ticket_id}", { params: { path: { ticket_id: open?.id ?? "" } }, body })),
    { onDone: (t) => setOpen(t) },
  );
  return (
    <>
      <PageHeader
        title="Support"
        description="Requests from travellers and properties, most urgent first."
        actions={
          <Select aria-label="Status" value={status} onChange={(e) => setStatus(e.target.value)} className="w-auto">
            <option value="">Open</option>
            <option value="resolved">Resolved</option>
            <option value="closed">Closed</option>
          </Select>
        }
      />
      <ErrorNotice error={list.error ?? send.error ?? update.error} className="mb-4" />
      <div className="grid gap-6 xl:grid-cols-[1fr_1fr]">
        <Card className="overflow-x-auto">
          <Table>
            <thead><tr><Th>Ticket</Th><Th>From</Th><Th>Priority</Th><Th>Status</Th></tr></thead>
            <tbody>
              {(list.data?.data ?? []).map((t) => (
                <tr key={t.id} className={open?.id === t.id ? "bg-surface-2" : undefined}>
                  <Td>
                    <button type="button" className="text-left font-medium text-brand hover:underline" onClick={() => load(t.id)}>{t.number}</button>
                    <div className="text-xs text-muted">{t.subject}</div>
                  </Td>
                  <Td>{label(t.requester_kind)} · {label(t.category)}</Td>
                  <Td><Badge tone={PRIORITY[t.priority] ?? "neutral"}>{t.priority}</Badge></Td>
                  <Td>{label(t.status)}</Td>
                </tr>
              ))}
            </tbody>
          </Table>
        </Card>
        {open ? (
          <Card>
            <CardHeader
              title={`${open.number} · ${open.subject}`}
              description={`${label(open.category)}${open.booking_reference ? ` · booking ${open.booking_reference}` : ""}`}
              actions={
                <div className="flex gap-2">
                  <Select aria-label="Priority" value={open.priority} onChange={(e) => update.mutate({ priority: e.target.value as never })} className="w-auto">
                    {["low", "normal", "high", "urgent"].map((p) => <option key={p} value={p}>{p}</option>)}
                  </Select>
                  <Button variant="secondary" onClick={() => update.mutate({ status: "resolved" })}>Resolve</Button>
                </div>
              }
            />
            <ul className="grid gap-2 px-5 py-4 text-sm">
              {(open.messages ?? []).map((m, i) => (
                <li key={i} className={`rounded-lg p-3 ${m.internal ? "border border-dashed border-warn bg-warn-bg" : m.author_kind === "staff" ? "bg-tint" : "bg-surface-2"}`}>
                  <p className="text-xs text-muted">{m.author_name} · {new Date(m.at).toLocaleString()}{m.internal ? " · internal note" : ""}</p>
                  <p className="whitespace-pre-line">{m.body}</p>
                </li>
              ))}
            </ul>
            <div className="grid gap-2 border-t border-line px-5 py-4">
              <textarea className="rounded border border-line px-3 py-2 text-sm" rows={3} value={reply} onChange={(e) => setReply(e.target.value)} placeholder="Reply" />
              <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={internal} onChange={(e) => setInternal(e.target.checked)} /> Internal note (not sent)</label>
              <div><Button disabled={!reply.trim() || send.isPending} onClick={() => send.mutate(undefined)}>{internal ? "Add note" : "Send reply"}</Button></div>
            </div>
          </Card>
        ) : <p className="text-sm text-muted">Choose a ticket.</p>}
      </div>
    </>
  );
}

export function FeedbackReport() {
  const { api } = useSession();
  const [days, setDays] = useState(30);
  const data = useQuery({ queryKey: ["feedback", days], queryFn: () => ok(api.GET("/api/v1/admin/feedback", { params: { query: { days } } })) });
  const f = data.data;
  return (
    <>
      <PageHeader
        title="Feedback"
        description="How travellers, visitors and properties rate Diyneco."
        actions={
          <Select aria-label="Period" value={String(days)} onChange={(e) => setDays(Number(e.target.value))} className="w-auto">
            <option value="7">7 days</option><option value="30">30 days</option><option value="90">90 days</option><option value="365">12 months</option>
          </Select>
        }
      />
      <ErrorNotice error={data.error} className="mb-4" />
      <div className="mb-6 grid gap-3 sm:grid-cols-3">
        {(f?.by_source ?? []).map((s) => (
          <Card key={s.source} className="p-5">
            <p className="text-sm text-muted">{label(s.source)}</p>
            <p className="mt-1 font-display text-3xl font-semibold">{s.average.toFixed(2)} <span className="text-base text-muted">/ 5</span></p>
            <p className="text-xs text-muted">{s.count} ratings</p>
          </Card>
        ))}
      </div>
      <Card>
        <CardHeader title="Latest" />
        <ul className="divide-y divide-line text-sm">
          {(f?.latest ?? []).map((x, i) => (
            <li key={i} className="px-5 py-3">
              <span className="text-[#f5a623]">{"★".repeat(x.rating)}</span><span className="text-line">{"★".repeat(5 - x.rating)}</span>
              <span className="ml-2 text-muted">{label(x.source)} · {label(x.topic)} · {formatDate(x.at)}</span>
              {x.comment ? <p className="mt-1">{x.comment}</p> : null}
            </li>
          ))}
        </ul>
      </Card>
    </>
  );
}
