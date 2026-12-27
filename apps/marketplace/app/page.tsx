import { Icon, type IconName } from "@diyneco/shared-ui";
import Link from "next/link";

import { destinations, featured, formatMoney } from "@/api";
import { CATEGORIES } from "@/categories";
import { MERCHANT_URL } from "@/config";
import { Horizon } from "@/Horizon";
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
      <section className="relative isolate bg-night text-on-night">
        <Horizon className="absolute inset-0 -z-10 h-full w-full" />
        <div className="mx-auto max-w-6xl px-4 pb-20 pt-16 sm:px-6 md:pb-28 md:pt-24">
          <h1 className="max-w-3xl text-balance font-display text-4xl font-semibold leading-[1.08] tracking-tight md:text-6xl">{t.hero_title}</h1>
          <p className="mt-5 max-w-2xl text-lg leading-relaxed text-on-night/75">{t.hero_sub}</p>
          <div className="mt-10 text-ink">
            <SearchBar />
          </div>
        </div>
      </section>

      <section className="mx-auto max-w-6xl px-4 py-14 sm:px-6" aria-labelledby="types">
        <h2 id="types" className="font-display text-2xl font-semibold tracking-tight sm:text-3xl">{t.browse_by_type}</h2>
        <ul className="mt-6 grid grid-cols-3 gap-3 lg:grid-cols-9">
          {CATEGORIES.map((c) => (
            <li key={c.key}>
              <Link
                href={`/search?${c.types.map((x) => `types=${x}`).join("&")}`}
                className="flex h-full min-h-28 flex-col items-center gap-3 rounded-2xl border border-transparent px-2 py-4 text-center text-sm font-medium text-ink transition hover:border-line hover:bg-surface"
              >
                <span className="flex size-12 items-center justify-center rounded-full bg-tint text-blue">
                  <Icon name={c.icon} className="size-6" />
                </span>
                {categoryName(locale, c.key)}
              </Link>
            </li>
          ))}
        </ul>
      </section>

      {promoted.length ? (
        <section className="mx-auto max-w-6xl px-4 pb-12 sm:px-6" aria-labelledby="featured">
          <h2 id="featured" className="font-display text-2xl font-semibold tracking-tight sm:text-3xl">Featured stays</h2>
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
          <h2 id="dest" className="font-display text-2xl font-semibold tracking-tight sm:text-3xl">{t.popular_destinations}</h2>
          <ul className="mt-5 grid grid-cols-2 gap-3 md:grid-cols-4">
            {places.map((d) => (
              <li key={`${d.country}-${d.city}`}>
                <Link
                  href={`/destinations/${d.country}/${encodeURIComponent(d.city ?? "")}`}
                  className="block h-full rounded-3xl border border-line bg-surface p-6 transition hover:border-blue/50 hover:shadow-card"
                >
                  <p className="font-display text-lg font-semibold">{d.city}</p>
                  <p className="text-sm text-muted">{d.region ?? d.country_name}</p>
                  <p className="mt-3 text-sm">
                    {d.count} {d.count === 1 ? t.property_one : t.properties}
                    {d.from_price ? ` · ${t.stays_from} ${formatMoney(d.from_price, locale)}` : ""}
                  </p>
                </Link>
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      <section className="border-y border-line bg-surface">
        <div className="mx-auto grid max-w-6xl gap-10 px-4 py-16 sm:px-6 lg:grid-cols-[1fr_2.2fr]">
          <h2 className="font-display text-2xl font-semibold tracking-tight sm:text-3xl">{t.how_title}</h2>
          <ul className="grid gap-8 md:grid-cols-3">
            {(
              [
                ["shield", t.how_1],
                ["tag", t.how_2],
                ["calendar", t.how_3],
              ] as [IconName, string][]
            ).map(([icon, text]) => (
              <li key={icon} className="border-t border-line pt-5">
                <Icon name={icon} className="size-6 text-blue" />
                <p className="mt-4 leading-relaxed text-ink">{text}</p>
              </li>
            ))}
          </ul>
        </div>
      </section>

      <section className="mx-auto max-w-6xl px-4 py-16 sm:px-6">
        <div className="flex flex-col items-start justify-between gap-6 rounded-3xl bg-night px-6 py-10 text-on-night sm:px-12 md:flex-row md:items-center">
          <div className="max-w-xl">
            <h2 className="font-display text-2xl font-semibold tracking-tight sm:text-3xl">{t.list_property}</h2>
            <p className="mt-2 text-on-night/75">{t.list_property_sub}</p>
          </div>
          <a href={`${MERCHANT_URL}/signup`} className="inline-flex h-12 shrink-0 items-center rounded-full bg-white px-6 font-semibold text-night-ink hover:bg-white/90">
            {t.list_property}
          </a>
        </div>
      </section>
    </>
  );
}
