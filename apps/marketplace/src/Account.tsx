"use client";

import type { components } from "@diyneco/api-client";
import { DuskScene, PasswordInput } from "@diyneco/shared-ui";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { type FormEvent, type ReactNode, useEffect, useState } from "react";

import { formatMoney } from "./api";
import { ChangeDates } from "./ChangeDates";
import { ApiProblem, call, problemText, savePdf } from "./client";
import { MyTables } from "./dining/MyTables";
import { Help } from "./Help";
import { orderText } from "./ordering/text";
import { WriteReview } from "./Reviews";
import { useSession } from "./Session";

type Booking = components["schemas"]["TravellerBooking"];
const field = "h-12 w-full rounded-[10px] border border-line bg-surface px-3";

function Shell({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="mx-auto max-w-5xl px-4 py-8 sm:px-6 sm:py-14">
      <div className="grid overflow-hidden rounded-3xl border border-line bg-surface shadow-card md:grid-cols-2">
        <DuskScene className="h-40 w-full bg-night md:h-full md:min-h-[34rem]" />
        <div className="flex flex-col justify-center px-6 py-10 sm:px-12">
          <h1 className="mb-8 text-balance font-title text-4xl leading-tight">{title}</h1>
          {children}
        </div>
      </div>
    </div>
  );
}

function useNext(): string {
  const next = useSearchParams().get("next") ?? "/account";
  return next.startsWith("/") && !next.startsWith("//") ? next : "/account";
}

function Problem({ text }: { text: string | null }) {
  return text ? (
    <p role="alert" className="rounded-lg bg-crit-bg p-3 text-sm text-crit">
      {text}
    </p>
  ) : null;
}

export function SignIn() {
  const { signIn, t } = useSession();
  const router = useRouter();
  const next = useNext();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setProblem(null);
    try {
      await signIn(email, password);
      router.push(next);
    } catch (err) {
      if (err instanceof ApiProblem && err.details?.reason === "email_unverified") {
        router.push(`/account/verify?email=${encodeURIComponent(email)}&next=${encodeURIComponent(next)}`);
        return;
      }
      setProblem(problemText(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Shell title={t.sign_in}>
      <form className="grid gap-4" onSubmit={submit}>
        <label className="grid gap-1 text-sm">
          {t.email}
          <input className={field} type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
        </label>
        <div className="grid gap-1 text-sm">
          <label htmlFor="password">{t.password}</label>
          <PasswordInput id="password" className="h-12" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
        </div>
        <Problem text={problem} />
        <button disabled={busy} className="h-12 rounded-[10px] bg-brand px-4 font-semibold text-on-brand disabled:opacity-60">
          {t.sign_in}
        </button>
        <div className="flex justify-between text-sm">
          <Link href="/account/forgot" className="text-blue">
            {t.forgot}
          </Link>
          <Link href={`/account/sign-up?next=${encodeURIComponent(next)}`} className="text-blue">
            {t.sign_up}
          </Link>
        </div>
      </form>
    </Shell>
  );
}

export function SignUp() {
  const { t } = useSession();
  const router = useRouter();
  const next = useNext();
  const [f, setF] = useState({ name: "", email: "", password: "", phone: "", marketing: false });
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  return (
    <Shell title={t.sign_up}>
      <form
        className="grid gap-4"
        onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          setProblem(null);
          try {
            await call("POST", "/customer/auth/register", {
              name: f.name.trim(),
              email: f.email.trim(),
              password: f.password,
              phone: f.phone.trim() || null,
              marketing_opt_in: f.marketing,
              marketing_consent_text: f.marketing ? t.marketing_consent : null,
            });
            router.push(`/account/verify?email=${encodeURIComponent(f.email.trim())}&next=${encodeURIComponent(next)}`);
          } catch (err) {
            setProblem(problemText(err));
          } finally {
            setBusy(false);
          }
        }}
      >
        <label className="grid gap-1 text-sm">
          {t.name}
          <input className={field} autoComplete="name" required maxLength={120} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
        </label>
        <label className="grid gap-1 text-sm">
          {t.email}
          <input className={field} type="email" autoComplete="email" required value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} />
        </label>
        <div className="grid gap-1 text-sm">
          <label htmlFor="password">{t.password}</label>
          <PasswordInput id="password" className="h-12" autoComplete="new-password" required minLength={12} value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} />
          <span className="text-xs text-muted">At least 12 characters.</span>
        </div>
        <label className="grid gap-1 text-sm">
          {t.phone}
          <input className={field} type="tel" autoComplete="tel" placeholder="+27821234567" value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} />
        </label>
        <label className="flex items-start gap-2 text-sm">
          <input type="checkbox" className="mt-1" checked={f.marketing} onChange={(e) => setF({ ...f, marketing: e.target.checked })} />
          {t.marketing_consent}
        </label>
        <p className="text-xs text-muted">{t.privacy_note}</p>
        <Problem text={problem} />
        <button disabled={busy} className="h-12 rounded-[10px] bg-brand px-4 font-semibold text-on-brand disabled:opacity-60">
          {t.sign_up}
        </button>
      </form>
    </Shell>
  );
}

export function Verify() {
  const { verify, t } = useSession();
  const router = useRouter();
  const params = useSearchParams();
  const next = useNext();
  const email = params.get("email") ?? "";
  const [code, setCode] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  const [sent, setSent] = useState(false);
  return (
    <Shell title={t.verify}>
      <form
        className="grid gap-4"
        onSubmit={async (e) => {
          e.preventDefault();
          setProblem(null);
          try {
            await verify(email, code.trim());
            router.push(next);
          } catch (err) {
            setProblem(problemText(err));
          }
        }}
      >
        <p className="text-sm text-muted">{email}</p>
        <label className="grid gap-1 text-sm">
          {t.code}
          <input className={`${field} text-center font-mono text-2xl tracking-[0.4em]`} inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6} required value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} />
        </label>
        <Problem text={problem} />
        <button className="h-12 rounded-[10px] bg-brand px-4 font-semibold text-on-brand">{t.verify}</button>
        <button
          type="button"
          className="text-sm text-blue"
          onClick={async () => {
            await call("POST", "/customer/auth/resend", { email }).catch(() => undefined);
            setSent(true);
          }}
        >
          {sent ? "✓" : t.send_new_code}
        </button>
      </form>
    </Shell>
  );
}

export function Forgot() {
  const { t } = useSession();
  const [email, setEmail] = useState("");
  const [stage, setStage] = useState<"ask" | "reset" | "done">("ask");
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  return (
    <Shell title={t.forgot}>
      {stage === "ask" ? (
        <form
          className="grid gap-4"
          onSubmit={async (e) => {
            e.preventDefault();
            await call("POST", "/customer/auth/forgot", { email }).catch(() => undefined);
            setStage("reset");
          }}
        >
          <label className="grid gap-1 text-sm">
            {t.email}
            <input className={field} type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
          </label>
          <button className="h-12 rounded-[10px] bg-brand px-4 font-semibold text-on-brand">{t.send_new_code}</button>
        </form>
      ) : stage === "reset" ? (
        <form
          className="grid gap-4"
          onSubmit={async (e) => {
            e.preventDefault();
            setProblem(null);
            try {
              await call("POST", "/customer/auth/reset", { email, code, password });
              setStage("done");
            } catch (err) {
              setProblem(problemText(err));
            }
          }}
        >
          <label className="grid gap-1 text-sm">
            {t.code}
            <input className={field} inputMode="numeric" pattern="[0-9]{6}" required value={code} onChange={(e) => setCode(e.target.value)} />
          </label>
          <div className="grid gap-1 text-sm">
            <label htmlFor="password">{t.password}</label>
            <PasswordInput id="password" className="h-12" autoComplete="new-password" minLength={12} required value={password} onChange={(e) => setPassword(e.target.value)} />
          </div>
          <Problem text={problem} />
          <button className="h-12 rounded-[10px] bg-brand px-4 font-semibold text-on-brand">{t.verify}</button>
        </form>
      ) : (
        <p>
          ✓{" "}
          <Link href="/account/sign-in" className="text-blue">
            {t.sign_in}
          </Link>
        </p>
      )}
    </Shell>
  );
}

export function AccountHome() {
  const { customer, ready, signOut, t, locale } = useSession();
  const router = useRouter();
  const [bookings, setBookings] = useState<Booking[] | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [reviewing, setReviewing] = useState<string | null>(null);
  const [changing, setChanging] = useState<string | null>(null);
  const [reviewed, setReviewed] = useState<string[]>([]);
  useEffect(() => {
    if (ready && !customer) router.replace("/account/sign-in");
    if (customer) call<{ data: Booking[] }>("GET", "/customer/bookings").then((r) => setBookings(r.data)).catch((e) => setProblem(problemText(e)));
  }, [ready, customer, router]);
  if (!customer) return null;
  const today = new Date().toISOString().slice(0, 10);
  const upcoming = (bookings ?? []).filter((b) => b.status === "confirmed" && b.departure_date >= today);
  const past = (bookings ?? []).filter((b) => !upcoming.includes(b));
  const row = (b: Booking) => (
    <li key={b.reference} className="grid gap-2 rounded-xl border border-line bg-surface p-4 sm:grid-cols-[1fr_auto]">
      <div>
        <p className="font-semibold">
          {b.property ? <Link href={`/stay/${b.property.slug}`} className="hover:underline">{b.property.name}</Link> : b.room_type}
          <span className="ml-2 rounded-full bg-surface-2 px-2 py-0.5 text-xs font-normal">{b.status}</span>
        </p>
        <p className="text-sm text-muted">
          {b.arrival_date} → {b.departure_date} · {b.room_type} · {t.reference} <span className="font-mono">{b.reference}</span>
        </p>
        {b.cancellation_fee ? (
          <p className="text-sm text-muted">
            {t.cancel_fee}: {formatMoney(b.cancellation_fee, locale)}
          </p>
        ) : null}
      </div>
      <div className="flex items-center gap-2 sm:flex-col sm:items-end">
        <span className="font-bold">{formatMoney(b.total, locale)}</span>
        {b.status === "confirmed" || b.status === "completed" ? (
          <button
            type="button"
            className="text-sm text-blue hover:underline"
            onClick={() => savePdf(`/customer/bookings/${b.reference}/confirmation.pdf`, `diyneco-${b.reference}.pdf`).catch((err) => setProblem(problemText(err)))}
          >
            {t.download_confirmation}
          </button>
        ) : null}
        {b.status === "confirmed" && b.arrival_date > today ? (
          <button type="button" className="text-sm text-blue hover:underline" aria-expanded={changing === b.reference} onClick={() => setChanging(changing === b.reference ? null : b.reference)}>
            {t.change_dates}
          </button>
        ) : null}
        {b.status === "confirmed" && b.arrival_date >= today ? (
          <button
            type="button"
            className="text-sm text-crit hover:underline"
            onClick={async () => {
              if (!window.confirm(`${t.cancel_booking}?\n\n${b.policy ?? ""}`)) return;
              try {
                const updated = await call<Booking>("POST", `/customer/bookings/${b.reference}/cancel`);
                setBookings((bookings ?? []).map((x) => (x.reference === b.reference ? updated : x)));
              } catch (err) {
                setProblem(problemText(err));
              }
            }}
          >
            {t.cancel_booking}
          </button>
        ) : null}
        {b.status !== "cancelled" && b.departure_date <= today && !reviewed.includes(b.reference) ? (
          <button type="button" className="text-sm text-blue hover:underline" onClick={() => setReviewing(reviewing === b.reference ? null : b.reference)}>
            Write a review
          </button>
        ) : null}
      </div>
      {changing === b.reference ? (
        <div className="sm:col-span-2">
          <ChangeDates
            booking={b}
            onDone={(updated) => {
              setBookings((bookings ?? []).map((x) => (x.reference === b.reference ? updated : x)));
              setChanging(null);
            }}
          />
        </div>
      ) : null}
      {reviewing === b.reference ? (
        <div className="sm:col-span-2">
          <WriteReview reference={b.reference} onDone={() => { setReviewed([...reviewed, b.reference]); setReviewing(null); }} />
        </div>
      ) : null}
    </li>
  );
  return (
    <div className="mx-auto max-w-4xl px-4 py-10">
      <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-display text-2xl font-semibold">{customer.name}</h1>
          <p className="text-sm text-muted">{customer.email}</p>
        </div>
        <button type="button" onClick={async () => { await signOut(); router.push("/"); }} className="rounded-full border border-line px-4 py-1.5 text-sm">
          {t.sign_out}
        </button>
      </div>
      <Problem text={problem} />
      <Link href="/my-stay" className="mb-6 flex items-center justify-between gap-3 rounded-2xl border border-line bg-surface p-5 hover:border-blue">
        <span>
          <span className="block font-display text-lg font-semibold">{orderText(locale).my_stay}</span>
          <span className="text-sm text-muted">{orderText(locale).same_bill}</span>
        </span>
        <span aria-hidden>→</span>
      </Link>
      <h2 className="mb-3 mt-4 font-display text-xl font-semibold">{t.my_bookings}</h2>
      {bookings === null ? <p className="text-muted">…</p> : null}
      {bookings && bookings.length === 0 ? (
        <p className="text-muted">
          <Link href="/search" className="text-blue">
            {t.search}
          </Link>
        </p>
      ) : null}
      <ul className="grid gap-3">{upcoming.map(row)}</ul>
      {past.length ? <ul className="mt-6 grid gap-3 opacity-80">{past.map(row)}</ul> : null}
      <MyTables />
      <Help />
      <div className="mt-12 border-t border-line pt-6 text-sm">
        <label className="mb-4 flex items-center gap-2">
          <input type="checkbox" defaultChecked={customer.notify_reminders ?? true} onChange={(e) => call("PATCH", "/customer/me", { notify_reminders: e.target.checked })} />
          Remind me before my stays
        </label>
        <label className="mb-6 flex items-center gap-2">
          <input type="checkbox" defaultChecked={customer.notify_review_requests ?? true} onChange={(e) => call("PATCH", "/customer/me", { notify_review_requests: e.target.checked })} />
          Ask me to review a stay afterwards
        </label>
        <button
          type="button"
          className="text-crit hover:underline"
          onClick={async () => {
            if (!window.confirm(`${t.delete_account}?`)) return;
            await call("DELETE", "/customer/me");
            await signOut().catch(() => undefined);
            router.push("/");
          }}
        >
          {t.delete_account}
        </button>
      </div>
    </div>
  );
}
