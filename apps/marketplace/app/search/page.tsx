import type { Metadata } from "next";
import Link from "next/link";

import { type Query, search } from "@/api";
import { Filters } from "@/Filters";
import { dict } from "@/i18n";
import { currentLocale } from "@/locale";
import { PropertyCard } from "@/PropertyCard";
import { SearchBar } from "@/SearchBar";

export const metadata: Metadata = { title: "Search stays", robots: { index: false, follow: true } };

const PASS = ["q", "country", "region", "city", "types", "amenities", "arrival", "departure", "adults", "children", "lat", "lng", "radius_km", "currency", "price_min", "price_max", "children_allowed", "pets_allowed", "min_rating", "sort", "page"];

export default async function SearchPage({ searchParams }: { searchParams: Promise<Query> }) {
  const sp = await searchParams;
  const locale = await currentLocale();
  const t = dict(locale);
  const query: Query = Object.fromEntries(PASS.filter((k) => sp[k] !== undefined).map((k) => [k, sp[k]]));
  const result = await search(query);
  const stayQs = new URLSearchParams();
  for (const k of ["arrival", "departure", "adults", "children"]) if (typeof sp[k] === "string") stayQs.set(k, sp[k] as string);
  const stayQuery = stayQs.size ? `?${stayQs}` : "";
  const flat = Object.fromEntries(Object.entries(sp).filter(([, v]) => typeof v === "string")) as Record<string, string>;
  const currencies = [...new Set((result?.data ?? []).map((c) => c.from_price?.currency).filter(Boolean))] as string[];
  const page = result?.page ?? 1;
  const pages = result ? Math.ceil(result.total / result.page_size) : 1;
  const pageHref = (n: number) => {
    const p = new URLSearchParams();
    for (const [k, v] of Object.entries(sp)) for (const x of Array.isArray(v) ? v : [v]) if (x) p.append(k, x);
    p.set("page", String(n));
    return `/search?${p}`;
  };
  return (
    <div className="mx-auto max-w-6xl px-4 py-6 sm:px-6">
      <SearchBar initial={flat} compact />
      <div className="mt-6 grid gap-6 lg:grid-cols-[260px_1fr]">
        <div>{result ? <Filters facets={result.facets} currencies={currencies} /> : null}</div>
        <div>
          <p className="mb-4 text-sm text-muted" aria-live="polite">
            {result ? `${result.total} ${t.results}` : t.no_results}
          </p>
          {result && result.data.length === 0 ? (
            <div className="rounded-[var(--radius-card)] border border-dashed border-line bg-surface p-10 text-center">
              <p className="text-4xl" aria-hidden>🔍</p>
              <p className="mt-3 text-muted">{t.no_results}</p>
            </div>
          ) : null}
          <ul className="grid gap-5 sm:grid-cols-2 xl:grid-cols-3">
            {(result?.data ?? []).map((p) => (
              <li key={p.id}>
                <PropertyCard p={p} t={t} locale={locale} query={stayQuery} />
              </li>
            ))}
          </ul>
          {pages > 1 ? (
            <nav className="mt-8 flex justify-center gap-2" aria-label="Pages">
              {page > 1 ? <Link href={pageHref(page - 1)} className="rounded-lg border border-line bg-surface px-3 py-1.5">←</Link> : null}
              <span className="px-3 py-1.5 text-sm">{page} / {pages}</span>
              {page < pages ? <Link href={pageHref(page + 1)} className="rounded-lg border border-line bg-surface px-3 py-1.5">→</Link> : null}
            </nav>
          ) : null}
        </div>
      </div>
    </div>
  );
}
