"use client";

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";

import { type Property, formatMoney } from "./api";
import { useSession } from "./Session";

/** Room types with the real price for the chosen dates; "Book" carries the exact total the
 * traveller saw, which the server checks again (PRICE_CHANGED if it moved). */
export function RoomOffers({ property }: { property: Property }) {
  const { t, locale } = useSession();
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const [arrival, setArrival] = useState(params.get("arrival") ?? "");
  const [departure, setDeparture] = useState(params.get("departure") ?? "");
  const [adults, setAdults] = useState(params.get("adults") ?? "2");
  const [children, setChildren] = useState(params.get("children") ?? "0");
  const field = "rounded-lg border border-line bg-surface px-3 py-2";
  return (
    <section aria-labelledby="rooms" className="grid gap-4">
      <h2 id="rooms" className="font-display text-xl font-semibold">
        {t.rooms}
      </h2>
      <form
        className="grid gap-2 rounded-xl border border-line bg-surface p-3 sm:grid-cols-5"
        onSubmit={(e) => {
          e.preventDefault();
          const p = new URLSearchParams(params.toString());
          p.set("arrival", arrival);
          p.set("departure", departure);
          p.set("adults", adults);
          p.set("children", children);
          router.push(`${pathname}?${p}`, { scroll: false });
        }}
      >
        <input type="date" aria-label={t.check_in} className={field} value={arrival} onChange={(e) => setArrival(e.target.value)} required />
        <input type="date" aria-label={t.check_out} className={field} value={departure} min={arrival} onChange={(e) => setDeparture(e.target.value)} required />
        <input type="number" aria-label={t.adults} min={1} max={20} className={field} value={adults} onChange={(e) => setAdults(e.target.value)} />
        <input type="number" aria-label={t.children} min={0} max={20} className={field} value={children} onChange={(e) => setChildren(e.target.value)} />
        <button className="rounded-lg bg-blue px-4 py-2 font-semibold text-white">{t.search}</button>
      </form>
      {!params.get("arrival") ? <p className="text-sm text-muted">{t.choose_dates}</p> : null}
      <ul className="grid gap-4">
        {property.room_types.map((rt) => {
          const q = rt.quote as null | {
            bookable: boolean;
            total: { amount_minor: number; currency: string };
            vat: { amount_minor: number; currency: string };
            problems: { code: string; message: string }[];
            nights: unknown[];
            charges: { name: string; amount: { amount_minor: number; currency: string } }[];
          };
          const book = new URLSearchParams({
            slug: property.slug,
            room_type_id: rt.id,
            arrival: params.get("arrival") ?? "",
            departure: params.get("departure") ?? "",
            adults: params.get("adults") ?? "2",
            children: params.get("children") ?? "0",
            total: q ? String(q.total.amount_minor) : "",
          });
          return (
            <li key={rt.id} className="grid gap-3 rounded-xl border border-line bg-surface p-4 sm:grid-cols-[160px_1fr_auto]">
              {rt.images[0] ? <img src={rt.images[0]} alt="" loading="lazy" className="aspect-[4/3] w-full rounded-lg object-cover" /> : <div className="hidden sm:block" />}
              <div>
                <h3 className="font-semibold">{rt.name}</h3>
                {rt.description ? <p className="mt-1 text-sm text-muted">{rt.description}</p> : null}
                <p className="mt-2 text-xs text-muted">
                  {t.sleeps} {rt.capacity}
                  {rt.beds.length ? ` · ${rt.beds.map((b) => `${b.count} ${String(b.kind).replace("_", " ")}`).join(", ")}` : ""}
                  {rt.size_m2 ? ` · ${rt.size_m2} m²` : ""}
                </p>
              </div>
              <div className="flex flex-col items-end justify-between gap-2 text-right">
                {q ? (
                  q.bookable ? (
                    <>
                      <p>
                        <span className="text-xl font-bold">{formatMoney(q.total, locale)}</span>
                        <span className="block text-xs text-muted">
                          {t.total_stay} · {q.nights.length} {t.nights}
                        </span>
                        {q.charges.map((c) => (
                          <span key={c.name} className="block text-xs text-muted">
                            {t.supplier === "" ? "" : `${c.name}: ${formatMoney(c.amount, locale)}`}
                          </span>
                        ))}
                      </p>
                      <Link href={`/book?${book}`} className="rounded-lg bg-green px-5 py-2 font-semibold text-white">
                        {t.book}
                      </Link>
                    </>
                  ) : (
                    <p className="max-w-48 text-sm text-crit">{q.problems[0]?.message ?? t.sold_out}</p>
                  )
                ) : (
                  <p>
                    <span className="text-xs text-muted">{t.stays_from} </span>
                    <span className="font-bold">{formatMoney(rt.from_price, locale)}</span>
                    <span className="block text-xs text-muted">{t.per_night}</span>
                  </p>
                )}
              </div>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
