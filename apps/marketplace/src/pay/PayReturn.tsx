"use client";

import type { components } from "@diyneco/api-client";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { type ReactNode, useEffect, useState } from "react";

import { formatMoney } from "../api";
import { call, problemText } from "../client";
import { card, primary, Problem, secondary } from "../ordering/parts";
import { useSession } from "../Session";
import { type Pending, pendingPayment } from "./pending";
import { payText } from "./text";

type Payment = components["schemas"]["GuestPaymentOut"];
type Booking = components["schemas"]["TravellerBooking"];

const UUID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;
const button = `${primary} inline-flex items-center justify-center`;

function Page({ children }: { children: ReactNode }) {
  return <div className="mx-auto max-w-lg px-4 py-12">{children}</div>;
}

function SignIn({ next }: { next: string }) {
  const { t } = useSession();
  return (
    <Page>
      <Link href={`/account/sign-in?next=${encodeURIComponent(next)}`} className={button}>{t.sign_in}</Link>
    </Page>
  );
}

/** Asks again every few seconds until `done`; the server asks the provider each time. */
function useAnswer<T>(ask: (() => Promise<T>) | null, done: (x: T) => boolean, key: string) {
  const [data, setData] = useState<T | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  useEffect(() => {
    if (!ask) return;
    let stop = false;
    let timer: ReturnType<typeof setTimeout>;
    const run = async (n: number) => {
      let finished = false;
      try {
        const got = await ask();
        if (stop) return;
        setData(got);
        setProblem(null);
        finished = done(got);
      } catch (e) {
        if (stop) return;
        setProblem(problemText(e));
        finished = n > 5;
      }
      if (!finished) timer = setTimeout(() => void run(n + 1), n < 20 ? 3_000 : 15_000);
    };
    void run(0);
    return () => {
      stop = true;
      clearTimeout(timer);
    };
  }, [key]); // `ask` and `done` follow from the key
  return { data, problem };
}

/** Where the provider sends the guest back (D121). Whatever this address says is not proof. */
export function PayReturn() {
  const { customer, ready, locale } = useSession();
  const t = payText(locale);
  const given = useSearchParams().get("externalReference") ?? "";
  const [pending, setPending] = useState<Pending | null | undefined>(undefined);
  useEffect(() => {
    setPending(pendingPayment() ?? (UUID.test(given) ? { payment: given, back: "/my-stay" } : null));
  }, [given]);
  if (!ready || pending === undefined) return null;
  if (!customer) return <SignIn next={`/pay/return${UUID.test(given) ? `?externalReference=${given}` : ""}`} />;
  if (!pending) {
    return (
      <Page>
        <section className={card}>
          <h1 className="font-display text-xl font-semibold">{t.unknown}</h1>
          <p className="mt-2 text-muted">{t.unknown_text}</p>
          <div className="mt-4 flex flex-wrap gap-2">
            <Link className={button} href="/my-stay">{t.back}</Link>
            <Link className={`${secondary} inline-flex items-center`} href="/account">{t.to_bookings}</Link>
          </div>
        </section>
      </Page>
    );
  }
  return "booking" in pending ? <BookingResult reference={pending.booking} /> : <BillResult id={pending.payment} back={pending.back} />;
}

function Waiting() {
  const { locale } = useSession();
  const t = payText(locale);
  return (
    <>
      <h1 className="font-display text-xl font-semibold">{t.checking}</h1>
      <p className="mt-2 text-muted">{t.checking_text}</p>
    </>
  );
}

function BillResult({ id, back }: { id: string; back: string }) {
  const { locale } = useSession();
  const t = payText(locale);
  const { data: p, problem } = useAnswer<Payment>(() => call("GET", `/customer/payments/${id}`), (x) => x.status !== "pending", id);
  return (
    <Page>
      <section className={card} role="status" aria-live="polite">
        {!p || p.status === "pending" ? <Waiting /> : <Outcome p={p} />}
        <div className="mt-3"><Problem text={problem} /></div>
        <Link className={`${button} mt-4`} href={back}>{t.back}</Link>
      </section>
    </Page>
  );
}

function Outcome({ p }: { p: Payment }) {
  const { locale } = useSession();
  const t = payText(locale);
  if (p.status === "succeeded") {
    return (
      <>
        <h1 className="font-display text-xl font-semibold text-good">{t.paid}</h1>
        {p.applied.amount_minor ? <p className="mt-2">{t.paid_text.replace("{a}", formatMoney(p.applied, locale)).replace("{h}", p.property)}</p> : null}
        {p.refunded.amount_minor && !p.applied.amount_minor ? <p className="mt-2">{t.returned.replace("{a}", formatMoney(p.refunded, locale))}</p> : null}
        {p.test_mode ? <p className="mt-2 text-sm text-warn">{t.test}</p> : null}
      </>
    );
  }
  const closed = p.status === "cancelled";
  return (
    <>
      <h1 className="font-display text-xl font-semibold">{closed ? t.closed : t.not_paid}</h1>
      <p className="mt-2 text-muted">{closed ? t.closed_text : t.not_paid_text}</p>
    </>
  );
}

function BookingResult({ reference }: { reference: string }) {
  const { locale } = useSession();
  const t = payText(locale);
  const { data: b, problem } = useAnswer<Booking>(
    () => call("POST", `/customer/bookings/${encodeURIComponent(reference)}/payment-check`),
    (x) => x.status !== "held" || x.payment_result === "failed",
    reference,
  );
  const paid = b?.status === "confirmed";
  const text = !b ? null : paid ? t.booking_done : b.payment_result === "late_refunded" ? t.booking_late : b.payment_result === "failed" || b.status !== "held" ? t.booking_failed : t.booking_held;
  return (
    <Page>
      <section className={card} role="status" aria-live="polite">
        {text ? (
          <>
            <h1 className="font-display text-xl font-semibold">{reference}</h1>
            <p className={`mt-2 ${paid ? "text-good" : ""}`}>{text}</p>
          </>
        ) : (
          <Waiting />
        )}
        <div className="mt-3"><Problem text={problem} /></div>
        <Link className={`${button} mt-4`} href="/account">{t.to_bookings}</Link>
      </section>
    </Page>
  );
}

/** The test provider's page: says plainly that it is a test and asks what should happen. */
export function PayTest() {
  const { customer, ready, locale } = useSession();
  const t = payText(locale);
  const id = useSearchParams().get("payment") ?? "";
  const [p, setP] = useState<Payment | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  useEffect(() => {
    if (customer && UUID.test(id)) call<Payment>("GET", `/customer/payments/${id}`).then(setP).catch((e) => setProblem(problemText(e)));
  }, [customer, id]);
  if (!ready) return null;
  if (!customer) return <SignIn next={`/pay/test?payment=${encodeURIComponent(id)}`} />;
  const finish = async (outcome: "succeeded" | "failed") => {
    setBusy(true);
    try {
      await call("POST", `/customer/payments/${id}/test-outcome`, { outcome });
      window.location.assign("/pay/return");
    } catch (e) {
      setProblem(problemText(e));
      setBusy(false);
    }
  };
  return (
    <Page>
      <section className="rounded-2xl border-2 border-dashed border-warn bg-warn-bg p-6">
        <p className="text-xs font-bold uppercase tracking-wide text-warn">{t.test_title}</p>
        {p ? (
          <>
            <h1 className="mt-2 font-display text-xl font-semibold text-ink">{t.test_for.replace("{h}", p.property).replace("{r}", p.reference)}</h1>
            <p className="mt-2 text-2xl font-semibold tabular-nums text-ink">{formatMoney(p.total, locale)}</p>
            <div className="mt-5 grid gap-2">
              <button type="button" disabled={busy || p.status !== "pending"} className={primary} onClick={() => finish("succeeded")}>{t.test_ok}</button>
              <button type="button" disabled={busy || p.status !== "pending"} className={secondary} onClick={() => finish("failed")}>{t.test_fail}</button>
            </div>
          </>
        ) : null}
        <div className="mt-3"><Problem text={problem} /></div>
      </section>
    </Page>
  );
}
