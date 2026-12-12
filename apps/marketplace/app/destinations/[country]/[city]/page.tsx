import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { search } from "@/api";
import { SITE_URL } from "@/config";
import { dict } from "@/i18n";
import { currentLocale } from "@/locale";
import { PropertyCard } from "@/PropertyCard";
import { SearchBar } from "@/SearchBar";

type Props = { params: Promise<{ country: string; city: string }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { country, city } = await params;
  const name = decodeURIComponent(city);
  return {
    title: `Places to stay in ${name}`,
    description: `Verified places to stay in ${name}: compare prices and book with Diyneco.`,
    alternates: { canonical: `${SITE_URL}/destinations/${country.toUpperCase()}/${encodeURIComponent(name)}` },
  };
}

export default async function CityPage({ params }: Props) {
  const { country, city } = await params;
  const name = decodeURIComponent(city);
  const locale = await currentLocale();
  const t = dict(locale);
  const result = await search({ country: country.toUpperCase(), city: name });
  if (!result || result.total === 0) notFound();
  return (
    <div className="mx-auto max-w-6xl px-4 py-10 sm:px-6">
      <h1 className="font-display text-3xl font-semibold">{t.stays_in} {name}</h1>
      <p className="mt-1 text-muted">{result.total} {t.properties}</p>
      <div className="mt-6"><SearchBar initial={{ city: name, label: name }} compact /></div>
      <ul className="mt-8 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
        {result.data.map((p) => (
          <li key={p.id}><PropertyCard p={p} t={t} locale={locale} query="" /></li>
        ))}
      </ul>
    </div>
  );
}
