import Link from "next/link";

import { destinations, featured, formatMoney } from "@/api";
import { CATEGORIES } from "@/categories";
import { MERCHANT_URL } from "@/config";
import { categoryName, dict } from "@/i18n";
import { currentLocale } from "@/locale";
import { PropertyCard } from "@/PropertyCard";
import { SearchBar } from "@/SearchBar";

export default async function Home() {
  const locale = await currentLocale();
  const t = dict(locale);
  const places = (await destinations()).filter((d) => d.city).slice(0, 8);
  const promoted = (await featured()).slice(0, 6);
  return (
    <>
      <section className="relative overflow-hidden bg-gradient-to-br from-brand via-[#0e2f68] to-[#0b4f6c] text-white">
        <div className="mx-auto max-w-6xl px-4 pb-16 pt-14 sm:px-6 md:pt-20">
          <p className="text-sm font-medium uppercase tracking-[0.2em] text-teal">{t.tagline}</p>
          <h1 className="mt-3 max-w-3xl font-display text-4xl font-semibold leading-tight md:text-5xl">{t.hero_title}</h1>
          <p className="mt-4 max-w-2xl text-lg text-white/80">{t.hero_sub}</p>
          <div className="mt-8 text-ink">
            <SearchBar />
          </div>
        </div>
      </section>

      <section className="mx-auto max-w-6xl px-4 py-12 sm:px-6" aria-labelledby="types">
        <h2 id="types" className="font-display text-2xl font-semibold">{t.browse_by_type}</h2>
        <ul className="mt-5 grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
          {CATEGORIES.map((c) => (
            <li key={c.key}>
              <Link
                href={`/search?${c.types.map((x) => `types=${x}`).join("&")}`}
                className="flex h-full items-center gap-3 rounded-[var(--radius-card)] border border-line bg-surface px-4 py-4 shadow-card transition hover:border-blue hover:shadow-float"
              >
                <span className="text-2xl" aria-hidden>{c.icon}</span>
                <span className="font-medium">{categoryName(locale, c.key)}</span>
              </Link>
            </li>
          ))}
        </ul>
      </section>

      {promoted.length ? (
        <section className="mx-auto max-w-6xl px-4 pb-12 sm:px-6" aria-labelledby="featured">
          <h2 id="featured" className="font-display text-2xl font-semibold">Featured stays</h2>
          <p className="mt-1 text-sm text-muted">Sponsored placements by verified properties.</p>
          <ul className="mt-5 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
            {promoted.map((p) => (
              <li key={p.id}><PropertyCard p={p} t={t} locale={locale} query="" /></li>
            ))}
          </ul>
        </section>
      ) : null}

      {places.length ? (
        <section className="mx-auto max-w-6xl px-4 pb-12 sm:px-6" aria-labelledby="dest">
          <h2 id="dest" className="font-display text-2xl font-semibold">{t.popular_destinations}</h2>
          <ul className="mt-5 grid grid-cols-2 gap-3 md:grid-cols-4">
            {places.map((d) => (
              <li key={`${d.country}-${d.city}`}>
                <Link
                  href={`/destinations/${d.country}/${encodeURIComponent(d.city ?? "")}`}
                  className="block rounded-[var(--radius-card)] bg-gradient-to-br from-tint to-tint-teal p-5 transition hover:shadow-float"
                >
                  <p className="font-display text-lg font-semibold">{d.city}</p>
                  <p className="text-sm text-muted">{d.region ?? d.country_name}</p>
                  <p className="mt-3 text-sm">
                    {d.count} {t.properties}
                    {d.from_price ? ` · ${t.stays_from} ${formatMoney(d.from_price, locale)}` : ""}
                  </p>
                </Link>
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      <section className="bg-surface py-14">
        <div className="mx-auto max-w-6xl px-4 sm:px-6">
          <h2 className="font-display text-2xl font-semibold">{t.how_title}</h2>
          <div className="mt-6 grid gap-6 md:grid-cols-3">
            {[["✓", t.how_1], ["€", t.how_2], ["↺", t.how_3]].map(([icon, text]) => (
              <div key={text} className="rounded-[var(--radius-card)] border border-line p-6">
                <span className="flex h-10 w-10 items-center justify-center rounded-full bg-tint text-lg text-blue" aria-hidden>{icon}</span>
                <p className="mt-4 text-sm leading-relaxed">{text}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      <section className="mx-auto max-w-6xl px-4 py-14 sm:px-6">
        <div className="flex flex-col items-start justify-between gap-4 rounded-2xl bg-brand p-8 text-white md:flex-row md:items-center">
          <div>
            <h2 className="font-display text-2xl font-semibold">{t.list_property}</h2>
            <p className="mt-1 text-white/80">{t.list_property_sub}</p>
          </div>
          <a href={`${MERCHANT_URL}/signup`} className="rounded-full bg-white px-6 py-3 font-semibold text-brand">{t.list_property}</a>
        </div>
      </section>
    </>
  );
}
