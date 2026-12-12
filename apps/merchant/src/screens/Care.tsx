"use client";

import { type components, ok } from "@diyneco/api-client";
import { Badge, Button, Card, CardHeader, EmptyState, ErrorNotice, Field, Input, PageHeader, Select, Textarea } from "@diyneco/shared-ui";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { useAction } from "../common";
import { useSession } from "../session";

// Reviews, Diyneco support and feedback (D109). The property can answer and report a review;
// only Diyneco can hide one, so reviews stay honest.

type Review = components["schemas"]["ReviewOut"];
type Ticket = components["schemas"]["TicketOut"];

export function Care() {
  return (
    <>
      <PageHeader title="Reviews & support" description="What guests say about you, your requests to Diyneco, and your feedback." />
      <ReviewsCard />
      <SupportCard />
      <FeedbackCard />
    </>
  );
}

function ReviewsCard() {
  const { api, can } = useSession();
  const list = useQuery({ queryKey: ["reviews"], queryFn: () => ok(api.GET("/api/v1/reviews")) });
  const rows = list.data?.data ?? [];
  const avg = rows.length ? rows.filter((r) => r.status === "published").reduce((a, r) => a + r.overall, 0) / Math.max(1, rows.filter((r) => r.status === "published").length) : null;
  return (
    <Card className="mb-6">
      <CardHeader title={`Guest reviews${avg ? ` · ${avg.toFixed(1)} / 10` : ""}`} description="Only guests who stayed through the marketplace can review." />
      <ErrorNotice error={list.error} className="mx-5 mt-3" />
      {rows.length === 0 ? <EmptyState title="No reviews yet" body="Guests are asked for a review the day after they check out." /> : null}
      <ul className="divide-y divide-line">
        {rows.map((r) => <ReviewRow key={r.id} review={r} canManage={can("listing.manage")} />)}
      </ul>
    </Card>
  );
}

function ReviewRow({ review, canManage }: { review: Review; canManage: boolean }) {
  const { api } = useSession();
  const [text, setText] = useState(review.response ?? "");
  const [reporting, setReporting] = useState(false);
  const path = { params: { path: { review_id: review.id } } };
  const respond = useAction(() => ok(api.POST("/api/v1/reviews/{review_id}/response", { ...path, body: { response: text.trim() } })), { success: "Response published." });
  const report = useAction(
    (reason: "offensive" | "false" | "personal_data" | "spam" | "not_a_guest" | "other") => ok(api.POST("/api/v1/reviews/{review_id}/report", { ...path, body: { reason, note: null } })),
    { success: "Reported to Diyneco.", onDone: () => setReporting(false) },
  );
  return (
    <li className="px-5 py-4 text-sm">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <p className="font-semibold">{review.title ?? "Review"} {review.status === "hidden" ? <Badge tone="crit">Hidden by Diyneco</Badge> : null}</p>
          <p className="text-xs text-muted">{review.reviewer_name} · stayed {review.stayed_on}</p>
        </div>
        <Badge tone={review.overall >= 8 ? "good" : review.overall >= 5 ? "info" : "warn"}>{review.overall}/10</Badge>
      </div>
      {review.body ? <p className="mt-2 whitespace-pre-line">{review.body}</p> : null}
      {canManage ? (
        <div className="mt-3 grid gap-2">
          <Textarea aria-label="Your public response" rows={2} maxLength={2000} placeholder="Reply publicly (optional)" value={text} onChange={(e) => setText(e.target.value)} />
          <div className="flex flex-wrap gap-2">
            <Button size="sm" variant="secondary" disabled={text.trim().length < 2 || respond.isPending} onClick={() => respond.mutate(undefined)}>
              {review.response ? "Update response" : "Publish response"}
            </Button>
            {reporting ? (
              <Select aria-label="Reason" className="w-auto" defaultValue="" onChange={(e) => e.target.value && report.mutate(e.target.value as never)}>
                <option value="">Why report it?</option>
                <option value="false">Not true</option>
                <option value="offensive">Offensive</option>
                <option value="personal_data">Personal information</option>
                <option value="not_a_guest">Not our guest</option>
                <option value="spam">Spam</option>
                <option value="other">Other</option>
              </Select>
            ) : (
              <Button size="sm" variant="ghost" onClick={() => setReporting(true)}>Report to Diyneco</Button>
            )}
          </div>
          <ErrorNotice error={respond.error ?? report.error} />
        </div>
      ) : null}
    </li>
  );
}

function SupportCard() {
  const { api } = useSession();
  const list = useQuery({ queryKey: ["tickets"], queryFn: () => ok(api.GET("/api/v1/support/tickets")) });
  const [f, setF] = useState({ category: "general", subject: "", message: "" });
  const [open, setOpen] = useState<Ticket | null>(null);
  const [reply, setReply] = useState("");
  const send = useAction(
    () => ok(api.POST("/api/v1/support/tickets", { body: { category: f.category as never, subject: f.subject.trim(), message: f.message.trim(), booking_reference: null } })),
    { success: (t) => `Sent to Diyneco support (${t.number}).`, onDone: (t) => { setF({ category: "general", subject: "", message: "" }); setOpen(t); } },
  );
  const answer = useAction(
    () => ok(api.POST("/api/v1/support/tickets/{ticket_id}/messages", { params: { path: { ticket_id: open?.id ?? "" } }, body: { message: reply.trim(), internal: null } })),
    { onDone: (t) => { setOpen(t); setReply(""); } },
  );
  return (
    <Card className="mb-6">
      <CardHeader title="Diyneco support" description="Questions about verification, bookings, billing or the apps." />
      <form className="grid gap-3 px-5 py-4 md:grid-cols-2" onSubmit={(e) => { e.preventDefault(); send.mutate(undefined); }}>
        <Field label="Topic">
          {(p) => (
            <Select {...p} value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })}>
              <option value="general">A question</option>
              <option value="verification">Verification</option>
              <option value="booking_dispute">A booking</option>
              <option value="payment_dispute">A payment or invoice</option>
              <option value="complaint">A complaint</option>
            </Select>
          )}
        </Field>
        <Field label="Subject">{(p) => <Input {...p} required minLength={3} maxLength={160} value={f.subject} onChange={(e) => setF({ ...f, subject: e.target.value })} />}</Field>
        <Field label="Message" className="md:col-span-2">{(p) => <Textarea {...p} rows={3} required maxLength={5000} value={f.message} onChange={(e) => setF({ ...f, message: e.target.value })} />}</Field>
        <div className="md:col-span-2"><Button type="submit" disabled={send.isPending}>Send</Button></div>
        <ErrorNotice error={send.error} className="md:col-span-2" />
      </form>
      <ul className="divide-y divide-line border-t border-line text-sm">
        {(list.data?.data ?? []).map((t) => (
          <li key={t.id}>
            <button type="button" className="flex w-full justify-between px-5 py-3 text-left hover:bg-surface-2" onClick={async () => setOpen(await ok(api.GET("/api/v1/support/tickets/{ticket_id}", { params: { path: { ticket_id: t.id } } })))}>
              <span>{t.number} · {t.subject}</span>
              <Badge tone={t.status === "resolved" || t.status === "closed" ? "good" : "info"}>{t.status.replace(/_/g, " ")}</Badge>
            </button>
          </li>
        ))}
      </ul>
      {open?.messages ? (
        <div className="border-t border-line px-5 py-4 text-sm">
          <p className="font-semibold">{open.number} · {open.subject}</p>
          <ul className="mt-2 grid gap-2">
            {open.messages.map((m, i) => (
              <li key={i} className={`rounded-lg p-2 ${m.author_kind === "staff" ? "bg-tint" : "bg-surface-2"}`}>
                <p className="text-xs text-muted">{m.author_name} · {new Date(m.at).toLocaleString()}</p>
                <p className="whitespace-pre-line">{m.body}</p>
              </li>
            ))}
          </ul>
          <div className="mt-3 flex gap-2">
            <Input aria-label="Reply" value={reply} onChange={(e) => setReply(e.target.value)} />
            <Button variant="secondary" disabled={!reply.trim()} onClick={() => answer.mutate(undefined)}>Reply</Button>
          </div>
        </div>
      ) : null}
    </Card>
  );
}

function FeedbackCard() {
  const { api } = useSession();
  const [rating, setRating] = useState(0);
  const [comment, setComment] = useState("");
  const send = useAction(() => ok(api.POST("/api/v1/feedback", { body: { rating, topic: "property_app", comment: comment.trim() || null, page: null } })), {
    success: "Thank you for your feedback.",
    onDone: () => { setRating(0); setComment(""); },
  });
  return (
    <Card className="mb-8">
      <CardHeader title="Rate Diyneco" description="How well does Diyneco work for your property? Your rating goes straight to the Diyneco team." />
      <div className="grid gap-3 px-5 py-4 text-sm">
        <div className="flex gap-1" role="radiogroup" aria-label="Rating">
          {[1, 2, 3, 4, 5].map((n) => (
            <button key={n} type="button" role="radio" aria-checked={rating === n} aria-label={`${n} stars`} onClick={() => setRating(n)} className={`text-3xl ${n <= rating ? "text-[#f5a623]" : "text-line"}`}>★</button>
          ))}
        </div>
        <Textarea aria-label="Comment" rows={2} maxLength={2000} placeholder="What should we improve? (optional)" value={comment} onChange={(e) => setComment(e.target.value)} />
        <div><Button disabled={!rating || send.isPending} onClick={() => send.mutate(undefined)}>Send</Button></div>
        <ErrorNotice error={send.error} />
      </div>
    </Card>
  );
}
