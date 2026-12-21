"use client";

import type { components } from "@diyneco/api-client";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";

import { formatMoney } from "./api";
import { call, problemText } from "./client";
import { useSession } from "./Session";

type Booking = components["schemas"]["TravellerBooking"];

/** The sandbox checkout (D111): test mode only, no money moves. With a live provider the
 * traveller goes to the provider's own page instead; either way the booking is confirmed only
 * when the server settles the payment. */
export function SandboxCheckout() {
  const { customer, ready, t, locale } = useSession();
  const ref = useSearchParams().get("ref") ?? "";
  const [booking, setBooking] = useState<Booking | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (customer && ref) call<Booking>("GET", `/customer/bookings/${ref}`).then(setBooking).catch((e) => setProblem(problemText(e)));
  }, [customer, ref]);
  const finish = async (outcome: "succeeded" | "failed") => {
    setBusy(true);
    setProblem(null);
    try {
      setBooking(await call<Booking>("POST", `/customer/bookings/${ref}/sandbox`, { outcome }));
    } catch (e) {
      setProblem(problemText(e));
    } finally {
      setBusy(false);
    }
  };
  if (!ready) return null;
  if (!customer) return <p className="mx-auto max-w-md px-4 py-12"><Link href="/account/sign-in" className="text-blue">{t.sign_in}</Link></p>;
  return (
    <div className="mx-auto max-w-lg px-4 py-12">
      <div className="rounded-2xl border-2 border-dashed border-warn bg-warn-bg p-6">
        <p className="text-xs font-bold uppercase tracking-wide text-warn">Test payment: no money moves</p>
        <h1 className="mt-2 font-display text-2xl font-semibold">Pay for booking {ref}</h1>
        {booking ? (
          <>
            <p className="mt-2 text-lg">{formatMoney(booking.total, locale)}</p>
            <p className="text-sm text-muted">
              {booking.property?.name} · {booking.arrival_date} → {booking.departure_date}
            </p>
            {booking.status === "held" && booking.payment_result !== "failed" ? (
              <div className="mt-5 flex flex-wrap gap-2">
                <button disabled={busy} onClick={() => finish("succeeded")} className="rounded-lg bg-green px-4 py-2 font-semibold text-white">
                  Simulate a successful payment
                </button>
                <button disabled={busy} onClick={() => finish("failed")} className="rounded-lg border border-line bg-surface px-4 py-2">
                  Simulate a failed payment
                </button>
              </div>
            ) : (
              <div className="mt-5 rounded-lg bg-surface p-4">
                <p className="font-semibold">
                  {booking.status === "confirmed" ? `✓ ${t.booked_title}` : booking.payment_result === "late_refunded" ? "The hold ran out, so your payment was refunded in full." : `Status: ${booking.status}`}
                </p>
                {booking.paid ? <p className="text-sm text-muted">Paid {formatMoney(booking.paid, locale)}{booking.refunded?.amount_minor ? ` · refunded ${formatMoney(booking.refunded, locale)}` : ""}</p> : null}
                <Link href="/account" className="mt-3 inline-block text-blue">{t.my_bookings}</Link>
              </div>
            )}
            {booking.payment_result === "failed" ? <p className="mt-3 text-sm text-crit">The payment failed and nothing was charged. The hold will end on its own: book again, or choose to pay at the property.</p> : null}
          </>
        ) : null}
        {problem ? <p className="mt-3 text-sm text-crit" role="alert">{problem}</p> : null}
      </div>
    </div>
  );
}
