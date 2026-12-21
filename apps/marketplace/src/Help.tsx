"use client";

import type { components } from "@diyneco/api-client";
import { useEffect, useState } from "react";

import { API_URL } from "./config";
import { call, problemText } from "./client";
import { useSession } from "./Session";

type Ticket = components["schemas"]["TicketOut"];
const CATEGORIES: [string, string][] = [
  ["general", "A question"],
  ["complaint", "A complaint"],
  ["booking_dispute", "A problem with a booking"],
  ["refund_request", "A refund or cancellation fee"],
  ["payment_dispute", "A payment"],
  ["property_complaint", "A property's conduct"],
];

/** Support requests for signed-in travellers (D109). */
export function Help() {
  const { customer } = useSession();
  const [tickets, setTickets] = useState<Ticket[]>([]);
  const [open, setOpen] = useState<Ticket | null>(null);
  const [f, setF] = useState({ category: "general", subject: "", message: "", booking_reference: "" });
  const [reply, setReply] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  const load = () => call<{ data: Ticket[] }>("GET", "/customer/tickets").then((r) => setTickets(r.data)).catch(() => undefined);
  useEffect(() => {
    if (customer) load();
  }, [customer]);
  if (!customer) return null;
  return (
    <section className="mt-10 grid gap-4" aria-labelledby="help">
      <h2 id="help" className="font-display text-xl font-semibold">Help and support</h2>
      <form
        className="grid gap-3 rounded-xl border border-line bg-surface p-4 text-sm"
        onSubmit={async (e) => {
          e.preventDefault();
          setProblem(null);
          try {
            const t = await call<Ticket>("POST", "/customer/tickets", { ...f, booking_reference: f.booking_reference.trim() || null });
            setF({ category: "general", subject: "", message: "", booking_reference: "" });
            setOpen(t);
            load();
          } catch (err) {
            setProblem(problemText(err));
          }
        }}
      >
        <div className="grid gap-3 sm:grid-cols-2">
          <select className="rounded border border-line bg-surface px-3 py-2" value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })} aria-label="Topic">
            {CATEGORIES.map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
          <input className="rounded border border-line px-3 py-2" placeholder="Booking reference (optional)" value={f.booking_reference} onChange={(e) => setF({ ...f, booking_reference: e.target.value })} />
        </div>
        <input className="rounded border border-line px-3 py-2" placeholder="Subject" required minLength={3} maxLength={160} value={f.subject} onChange={(e) => setF({ ...f, subject: e.target.value })} />
        <textarea className="rounded border border-line px-3 py-2" rows={4} required maxLength={5000} placeholder="How can we help?" value={f.message} onChange={(e) => setF({ ...f, message: e.target.value })} />
        {problem ? <p className="text-crit" role="alert">{problem}</p> : null}
        <button className="justify-self-start rounded-lg bg-blue px-4 py-2 font-semibold text-white">Send to Diyneco support</button>
      </form>
      {tickets.length ? (
        <ul className="grid gap-2 text-sm">
          {tickets.map((t) => (
            <li key={t.id}>
              <button type="button" className="flex w-full justify-between rounded-lg border border-line bg-surface px-3 py-2 text-left" onClick={async () => setOpen(await call<Ticket>("GET", `/customer/tickets/${t.id}`))}>
                <span>{t.number} · {t.subject}</span>
                <span className="text-muted">{t.status.replace(/_/g, " ")}</span>
              </button>
            </li>
          ))}
        </ul>
      ) : null}
      {open?.messages ? (
        <div className="rounded-xl border border-line bg-surface p-4 text-sm">
          <p className="font-semibold">{open.number} · {open.subject}</p>
          <ul className="mt-2 grid gap-2">
            {open.messages.map((m, i) => (
              <li key={i} className={`rounded-lg p-2 ${m.author_kind === "staff" ? "bg-tint" : "bg-surface-2"}`}>
                <p className="text-xs text-muted">{m.author_name} · {new Date(m.at).toLocaleString()}</p>
                <p className="whitespace-pre-line">{m.body}</p>
              </li>
            ))}
          </ul>
          <form className="mt-3 flex gap-2" onSubmit={async (e) => { e.preventDefault(); if (!reply.trim()) return; setOpen(await call<Ticket>("POST", `/customer/tickets/${open.id}/messages`, { message: reply })); setReply(""); }}>
            <input className="flex-1 rounded border border-line px-3 py-2" placeholder="Reply" value={reply} onChange={(e) => setReply(e.target.value)} />
            <button className="rounded-lg border border-line px-3">Send</button>
          </form>
        </div>
      ) : null}
    </section>
  );
}

/** "How was your experience?" for anyone, signed in or not (D109). */
export function FeedbackWidget() {
  const { customer } = useSession();
  const [rating, setRating] = useState(0);
  const [comment, setComment] = useState("");
  const [sent, setSent] = useState(false);
  if (sent) return <p className="text-sm text-green">Thank you for your feedback.</p>;
  return (
    <form
      className="grid gap-2 text-sm"
      onSubmit={async (e) => {
        e.preventDefault();
        if (!rating) return;
        const body = { rating, comment: comment.trim() || null, page: window.location.pathname.slice(0, 200) };
        try {
          if (customer) await call("POST", "/customer/feedback", body);
          else await fetch(`${API_URL}/api/v1/marketplace/feedback`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
          setSent(true);
        } catch {
          setSent(true);
        }
      }}
    >
      <p className="font-semibold">How is your experience with Diyneco?</p>
      <div className="flex gap-1" role="radiogroup" aria-label="Rating">
        {[1, 2, 3, 4, 5].map((n) => (
          <button key={n} type="button" role="radio" aria-checked={rating === n} aria-label={`${n} star${n > 1 ? "s" : ""}`} onClick={() => setRating(n)} className={`text-2xl ${n <= rating ? "text-[#f5a623]" : "text-line"}`}>
            ★
          </button>
        ))}
      </div>
      {rating ? (
        <>
          <textarea className="rounded border border-line px-2 py-1.5" rows={2} maxLength={2000} placeholder="Tell us more (optional)" value={comment} onChange={(e) => setComment(e.target.value)} />
          <button className="justify-self-start rounded-lg bg-brand px-3 py-1.5 text-white">Send</button>
        </>
      ) : null}
    </form>
  );
}
