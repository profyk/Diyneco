import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { destinations, formatMoney, search } from "@/api";
import { SITE_URL } from "@/config";
import { dict } from "@/i18n";
import { currentLocale } from "@/locale";
import { PropertyCard } from "@/PropertyCard";

type Props = { params: Promise<{ country: string }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { country } = await params;
  const d = await destinations(country.toUpperCase());
  const name = d[0]?.country_name ?? country;
  return {
    title: `Places to stay in ${name}`,
    description: `Verified hotels, guest houses, lodges and safari camps in ${name}.`,
    alternates: { canonical: `${SITE_URL}/destinations/${country.toUpperCase()}` },
  };
}

export default async function CountryPage({ params }: Props) {
  const { country } = await params;
  const code = country.toUpperCase();
  const locale = await currentLocale();
  const t = dict(locale);
  const places = await destinations(code);
  if (!places.length) notFound();
  const result = await search({ country: code });
  const cities = places.filter((p) => p.city);
  return (
    <div className="mx-auto max-w-6xl px-4 py-10 sm:px-6">
      <h1 className="font-display text-3xl font-semibold">{t.stays_in} {places[0]?.country_name}</h1>
      <ul className="mt-6 flex flex-wrap gap-2">
        {cities.map((c) => (
          <li key={c.city}>
            <Link href={`/destinations/${code}/${encodeURIComponent(c.city ?? "")}`} className="rounded-full border border-line bg-surface px-3 py-1.5 text-sm hover:border-blue">
              {c.city} · {c.count}
              {c.from_price ? ` · ${formatMoney(c.from_price, locale)}` : ""}
            </Link>
          </li>
        ))}
      </ul>
      <ul className="mt-8 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
        {(result?.data ?? []).map((p) => (
          <li key={p.id}><PropertyCard p={p} t={t} locale={locale} query="" /></li>
        ))}
      </ul>
    </div>
  );
}
