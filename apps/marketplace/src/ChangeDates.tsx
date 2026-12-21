"use client";

import type { components } from "@diyneco/api-client";
import { type FormEvent, useState } from "react";

import { formatMoney } from "./api";
import { call, problemText } from "./client";
import { useSession } from "./Session";

type Booking = components["schemas"]["TravellerBooking"];
type Quote = components["schemas"]["ChangeQuote"];

/** Moves a booking to new dates (D112): the server prices them first, and the change goes
 * through only at the total shown here. */
export function ChangeDates({ booking, onDone }: { booking: Booking; onDone: (b: Booking) => void }) {
  const { t, locale } = useSession();
  const [arrival, setArrival] = useState(booking.arrival_date);
  const [departure, setDeparture] = useState(booking.departure_date);
  const [quote, setQuote] = useState<Quote | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const url = `/customer/bookings/${booking.reference}`;

  const run = async (work: () => Promise<void>) => {
    setBusy(true);
    setProblem(null);
    try {
      await work();
    } catch (err) {
      setQuote(null);
      setProblem(problemText(err));
    } finally {
      setBusy(false);
    }
  };
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void run(async () => {
      if (!quote) {
        setQuote(await call<Quote>("POST", `${url}/change-quote`, { arrival, departure }));
        return;
      }
      onDone(
        await call<Booking>(
          "POST",
          `${url}/change-dates`,
          { arrival, departure, expected_total_minor: quote.new_total.amount_minor },
          { idem: true },
        ),
      );
    });
  };
  const input = "rounded-lg border border-line bg-surface px-3 py-2";
  return (
    <form onSubmit={submit} className="grid gap-3 border-t border-line pt-3">
      <div className="flex flex-wrap gap-3">
        <label className="grid gap-1 text-sm">
          {t.check_in}
          <input className={input} type="date" required disabled={busy} value={arrival} onChange={(e) => { setArrival(e.target.value); setQuote(null); }} />
        </label>
        <label className="grid gap-1 text-sm">
          {t.check_out}
          <input className={input} type="date" required disabled={busy} min={arrival} value={departure} onChange={(e) => { setDeparture(e.target.value); setQuote(null); }} />
        </label>
      </div>
      {quote ? (
        <p aria-live="polite" className="text-sm">
          {t.new_total}: <strong>{formatMoney(quote.new_total, locale)}</strong> ({formatMoney(quote.current_total, locale)})
        </p>
      ) : null}
      {problem ? (
        <p role="alert" className="rounded-lg bg-crit-bg p-3 text-sm text-crit">
          {problem}
        </p>
      ) : null}
      <button disabled={busy} className="justify-self-start rounded-lg bg-blue px-4 py-2 text-sm font-semibold text-white disabled:opacity-60">
        {quote ? t.confirm_change : t.check_price}
      </button>
    </form>
  );
}
