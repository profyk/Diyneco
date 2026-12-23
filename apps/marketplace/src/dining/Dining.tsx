import Link from "next/link";

import type { Outlet } from "../api";
import type { Key } from "../i18n";
import type { OrderText } from "../ordering/text";

/** The property's restaurants, bars and spas a traveller can reserve (D115, D116). */
export function Dining({ slug, outlets, t, words }: { slug: string; outlets: Outlet[]; t: Record<Key, string>; words: OrderText }) {
  if (!outlets.length) return null;
  const today = (new Date().getDay() + 6) % 7; // the API counts from Monday
  return (
    <section id="dining" aria-labelledby="dining-title" className="grid gap-4">
      <h2 id="dining-title" className="font-display text-xl font-semibold">{t.dining}</h2>
      <ul className="grid gap-3">
        {outlets.map((o) => {
          const hours = o.hours.filter((h) => h.weekday === today).map((h) => `${h.opens}–${h.closes}`).join(", ");
          return (
            <li key={o.id} className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-line bg-surface p-4">
              <div>
                <p className="font-semibold">{o.name}</p>
                {o.description ? <p className="mt-1 text-sm text-muted">{o.description}</p> : null}
                <p className="mt-1 text-sm text-muted">{t.open_today}: {hours || t.closed}</p>
              </div>
              <span className="flex flex-wrap gap-2">
              {o.kind === "restaurant" || o.kind === "bar" ? (
                <Link href={`/stay/${slug}/menu`} className="rounded-lg border border-line px-4 py-2 font-semibold">{words.see_menu}</Link>
              ) : null}
              {o.hours.length ? (
                <Link href={`/reserve?${new URLSearchParams({ slug, outlet: o.id })}`} className="rounded-lg bg-blue px-4 py-2 font-semibold text-white">{t.reserve_table}</Link>
              ) : null}
              </span>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
