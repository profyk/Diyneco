import { Icon, propertyTypeLabel } from "@diyneco/shared-ui";
import Link from "next/link";

import { type Card, formatMoney } from "./api";
import type { Key, Locale } from "./i18n";

export function PropertyCard({ p, t, locale, query }: { p: Card; t: Record<Key, string>; locale: Locale; query: string }) {
  return (
    <article className="group h-full overflow-hidden rounded-3xl border border-line bg-surface shadow-card transition hover:shadow-float">
      <Link href={`/stay/${p.slug}${query}`} className="block">
        <div className="relative aspect-[4/3] bg-surface-2">
          {p.image ? (
            <img src={p.image} alt="" loading="lazy" className="h-full w-full object-cover transition duration-300 group-hover:scale-[1.02]" />
          ) : (
            <div className="flex h-full items-center justify-center text-muted" aria-hidden>
              <Icon name="building" className="size-10" />
            </div>
          )}
          <span className="absolute left-3 top-3 inline-flex items-center gap-1.5 rounded-full bg-surface/95 px-2.5 py-1 text-xs font-semibold text-green shadow"><Icon name="shield" className="size-3.5" /> {t.verified}</span>
          {p.sponsored ? <span className="absolute right-3 top-3 rounded-full bg-ink/80 px-2.5 py-1 text-xs font-medium text-white">Sponsored</span> : null}
        </div>
        <div className="grid gap-1 p-4">
          <p className="text-sm text-muted">
            {propertyTypeLabel(p.property_type)} · {p.city ?? p.region ?? p.country_name}
            {p.distance_km != null ? ` · ${p.distance_km} ${t.km_away}` : ""}
          </p>
          <h3 className="font-display text-lg font-semibold leading-snug text-ink">{p.name}</h3>
          {p.headline ? <p className="line-clamp-2 text-sm text-muted">{p.headline}</p> : null}
          <div className="mt-2 flex items-end justify-between">
            {p.stay ? (
              <p>
                <span className="text-lg font-bold text-ink">{formatMoney(p.stay.total, locale)}</span>
                <span className="block text-xs text-muted">
                  {t.total_stay} · {p.stay.nights} {t.nights}
                </span>
              </p>
            ) : p.from_price ? (
              <p>
                <span className="text-xs text-muted">{t.stays_from} </span>
                <span className="text-lg font-bold text-ink">{formatMoney(p.from_price, locale)}</span>
                <span className="text-xs text-muted"> {t.per_night}</span>
              </p>
            ) : (
              <span />
            )}
            <span className="flex flex-col items-end gap-1">
              {p.rating ? (
                <span className="rounded-md bg-brand px-2 py-0.5 text-sm font-semibold text-on-brand" title={`${p.review_count} reviews`}>
                  {p.rating.toFixed(1)}
                </span>
              ) : null}
              {p.inspected ? <span className="rounded-full bg-tint-teal px-2 py-0.5 text-xs text-teal">{t.inspected}</span> : null}
            </span>
          </div>
        </div>
      </Link>
    </article>
  );
}
