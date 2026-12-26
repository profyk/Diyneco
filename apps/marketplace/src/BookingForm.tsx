"use client";

import type { components } from "@diyneco/api-client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { type Property, formatMoney } from "./api";
import { ApiProblem, call, problemText } from "./client";
import { leaveToPay } from "./pay/pending";
import { payText } from "./pay/text";
import { useSession } from "./Session";

type Booking = components["schemas"]["TravellerBooking"];
type Online = components["schemas"]["BookingPayOptions"];

export function BookingForm({ property, query }: { property: Property; query: Record<string, string> }) {
  const { customer, ready, t, locale } = useSession();
  const router = useRouter();
  const rt = property.room_types.find((r) => r.id === query.room_type_id);
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [requests, setRequests] = useState("");
  const [accepted, setAccepted] = useState(false);
  const [payment, setPayment] = useState<"at_property" | "online">("at_property");
  const [online, setOnline] = useState<Online | null>(null); // offered only where the property takes it
  useEffect(() => {
    call<Online>("GET", `/marketplace/properties/${encodeURIComponent(property.slug)}/payment-options`).then(setOnline).catch(() => setOnline(null));
  }, [property.slug]);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [done, setDone] = useState<Booking | null>(null);
  const quote = rt?.quote as null | { bookable: boolean; total: { amount_minor: number; currency: string }; vat: { amount_minor: number; currency: string }; nights: { date: string; total: { amount_minor: number; currency: string } }[]; charges: { name: string; amount: { amount_minor: number; currency: string } }[] };

  if (!rt || !quote) return <p className="text-crit">{t.sold_out}</p>;
  if (done) {
    return (
      <div className="rounded-2xl border border-good/30 bg-good-bg p-6">
        <h1 className="font-display text-2xl font-semibold text-green">✓ {t.booked_title}</h1>
        <p className="mt-2">
          {t.reference}: <strong className="font-mono text-lg">{done.reference}</strong>
        </p>
        <p className="mt-1 text-sm text-muted">
          {property.name} · {done.arrival_date} → {done.departure_date} · {formatMoney(done.total, locale)}
        </p>
        <p className="mt-3 text-sm">{t.pay_at_property}</p>
        <Link href="/account" className="mt-4 inline-block rounded-lg bg-brand px-4 py-2 text-white">
          {t.my_bookings}
        </Link>
      </div>
    );
  }
  const signInHref = `/account/sign-in?next=${encodeURIComponent(`/book?${new URLSearchParams(query)}`)}`;
  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_360px]">
      <form
        className="grid gap-4 rounded-2xl border border-line bg-surface p-5"
        onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          setProblem(null);
          try {
            const made = await call<Booking>(
                "POST",
                "/customer/bookings",
                {
                  slug: property.slug,
                  room_type_id: rt.id,
                  arrival: query.arrival,
                  departure: query.departure,
                  adults: Number(query.adults ?? 2),
                  children: Number(query.children ?? 0),
                  guest_name: name.trim() || null,
                  guest_phone: phone.trim() || null,
                  special_requests: requests.trim() || null,
                  expected_total_minor: quote.total.amount_minor,
                  accept_policy: accepted,
                  payment,
                },
                { idem: true },
              );
            if (made.checkout_url) {
              // The provider's own page; the test provider's page is ours.
              if (new URL(made.checkout_url, window.location.href).origin === window.location.origin) router.push(`/book/pay?ref=${made.reference}`);
              else leaveToPay({ booking: made.reference }, made.checkout_url);
              return;
            }
            setDone(made);
          } catch (err) {
            if (err instanceof ApiProblem && err.code === "PRICE_CHANGED") router.refresh();
            setProblem(problemText(err));
          } finally {
            setBusy(false);
          }
        }}
      >
        <h1 className="font-display text-2xl font-semibold">{t.review_booking}</h1>
        {!ready ? null : !customer ? (
          <div className="rounded-xl bg-tint p-4 text-sm">
            <Link href={signInHref} className="font-semibold text-blue">
              {t.sign_in}
            </Link>{" "}
            / <Link href={`/account/sign-up?next=${encodeURIComponent(`/book?${new URLSearchParams(query)}`)}`} className="font-semibold text-blue">{t.sign_up}</Link>
          </div>
        ) : (
          <>
            <h2 className="font-semibold">{t.guest_details}</h2>
            <label className="grid gap-1 text-sm">
              {t.name}
              <input className="rounded-lg border border-line px-3 py-2" placeholder={customer.name} value={name} onChange={(e) => setName(e.target.value)} maxLength={120} />
            </label>
            <label className="grid gap-1 text-sm">
              {t.phone}
              <input className="rounded-lg border border-line px-3 py-2" placeholder={customer.phone ?? "+27…"} value={phone} onChange={(e) => setPhone(e.target.value)} />
            </label>
            <label className="grid gap-1 text-sm">
              {t.special_requests}
              <textarea className="rounded-lg border border-line px-3 py-2" rows={3} maxLength={1000} value={requests} onChange={(e) => setRequests(e.target.value)} />
            </label>
            <div className="rounded-xl bg-surface-2 p-4 text-sm">
              <p className="font-semibold">{t.cancellation}</p>
              <p className="mt-1 text-muted">{property.policy}</p>
              {property.house_rules ? (
                <>
                  <p className="mt-3 font-semibold">{t.house_rules}</p>
                  <p className="mt-1 whitespace-pre-line text-muted">{property.house_rules}</p>
                </>
              ) : null}
            </div>
            <fieldset className="grid gap-2 text-sm">
              <legend className="mb-1 font-semibold">Payment</legend>
              <label className="flex items-center gap-2">
                <input type="radio" name="payment" checked={payment === "at_property"} onChange={() => setPayment("at_property")} />
                {t.pay_at_property}
              </label>
              {online?.available ? (
                <>
                  <label className="flex items-center gap-2">
                    <input type="radio" name="payment" checked={payment === "online"} onChange={() => setPayment("online")} />
                    {payText(locale).online_now.replace("{p}", online.provider ?? "")}
                  </label>
                  {online.test_mode ? <p className="text-warn">{payText(locale).test}</p> : <p className="text-muted">{payText(locale).secure.replace("{p}", online.provider ?? "")}</p>}
                </>
              ) : null}
            </fieldset>
            <label className="flex items-start gap-2 text-sm">
              <input type="checkbox" className="mt-1" checked={accepted} onChange={(e) => setAccepted(e.target.checked)} required />
              {t.accept_policy}
            </label>
            {problem ? (
              <p role="alert" className="rounded-lg bg-crit-bg p-3 text-sm text-crit">
                {problem}
              </p>
            ) : null}
            <button disabled={busy || !accepted} className="rounded-lg bg-green px-5 py-3 font-semibold text-white disabled:opacity-50">
              {busy ? "…" : `${t.confirm_booking} · ${formatMoney(quote.total, locale)}`}
            </button>
            <p className="text-xs text-muted">{t.pay_at_property}</p>
          </>
        )}
      </form>
      <aside className="h-fit rounded-2xl border border-line bg-surface p-5 text-sm">
        {property.images[0] ? <img src={property.images[0].thumb} alt="" className="mb-3 aspect-[4/3] w-full rounded-lg object-cover" /> : null}
        <p className="font-display text-lg font-semibold">{property.name}</p>
        <p className="text-muted">{rt.name}</p>
        <p className="mt-2">
          {query.arrival} → {query.departure} · {query.adults} {t.adults.toLowerCase()}
          {query.children && query.children !== "0" ? `, ${query.children} ${t.children.toLowerCase()}` : ""}
        </p>
        <ul className="mt-3 grid gap-1 border-t border-line pt-3">
          {quote.nights.map((n) => (
            <li key={n.date} className="flex justify-between">
              <span>{n.date}</span>
              <span>{formatMoney(n.total, locale)}</span>
            </li>
          ))}
          {quote.charges.map((c) => (
            <li key={c.name} className="flex justify-between text-muted">
              <span>{c.name}</span>
              <span>{formatMoney(c.amount, locale)}</span>
            </li>
          ))}
          <li className="flex justify-between border-t border-line pt-2 text-base font-bold">
            <span>Total</span>
            <span>{formatMoney(quote.total, locale)}</span>
          </li>
          {quote.vat.amount_minor ? <li className="text-xs text-muted">Includes {formatMoney(quote.vat, locale)} VAT</li> : null}
        </ul>
        <p className="mt-4 border-t border-line pt-3 text-xs text-muted">
          {t.supplier}: {property.supplier.legal_name}
          {property.supplier.registration_number ? ` (${property.supplier.registration_number})` : ""}
        </p>
      </aside>
    </div>
  );
}
