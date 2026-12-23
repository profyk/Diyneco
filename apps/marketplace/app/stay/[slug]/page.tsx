import { propertyTypeLabel } from "@diyneco/shared-ui";
import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { type Query, formatMoney, outlets, property } from "@/api";
import { SITE_URL } from "@/config";
import { Dining } from "@/dining/Dining";
import { dict } from "@/i18n";
import { currentLocale } from "@/locale";
import { orderText } from "@/ordering/text";
import { Reviews } from "@/Reviews";
import { RoomOffers } from "@/RoomOffers";
import { SaveButton } from "@/SaveButton";

type Props = { params: Promise<{ slug: string }>; searchParams: Promise<Query> };

function pick(sp: Query): Query {
  return { arrival: sp.arrival, departure: sp.departure, adults: sp.adults, children: sp.children };
}

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { slug } = await params;
  const p = await property(slug, {});
  if (!p) return { title: "Not found", robots: { index: false } };
  const where = [p.city, p.region, p.country_name].filter(Boolean).join(", ");
  return {
    title: `${p.name}, ${where}`,
    description: p.headline ?? p.description.slice(0, 160),
    alternates: { canonical: `${SITE_URL}/stay/${p.slug}` },
    openGraph: { title: p.name, description: p.headline ?? undefined, images: p.images.slice(0, 1).map((i) => i.url) },
  };
}

export default async function Stay({ params, searchParams }: Props) {
  const { slug } = await params;
  const sp = await searchParams;
  const locale = await currentLocale();
  const t = dict(locale);
  const [p, places] = await Promise.all([property(slug, pick(sp)), outlets(slug)]);
  if (!p) notFound();
  const where = [p.city, p.region, p.country_name].filter(Boolean).join(", ");
  // schema.org structured data for search engines (only public facts).
  const jsonLd = {
    "@context": "https://schema.org",
    "@type": p.property_type === "hotel" || p.property_type === "boutique_hotel" ? "Hotel" : "LodgingBusiness",
    name: p.name,
    description: p.headline ?? p.description.slice(0, 300),
    url: `${SITE_URL}/stay/${p.slug}`,
    image: p.images.slice(0, 5).map((i) => i.url),
    address: { "@type": "PostalAddress", streetAddress: p.address_line, addressLocality: p.city, addressRegion: p.region, addressCountry: p.country },
    ...(p.latitude != null ? { geo: { "@type": "GeoCoordinates", latitude: p.latitude, longitude: p.longitude } } : {}),
    ...(p.from_price ? { priceRange: `${t.stays_from} ${formatMoney(p.from_price, "en")}` } : {}),
    amenityFeature: p.amenities.map((a) => ({ "@type": "LocationFeatureSpecification", name: a, value: true })),
    ...(p.rating && p.review_count ? { aggregateRating: { "@type": "AggregateRating", ratingValue: p.rating, bestRating: 10, worstRating: 1, reviewCount: p.review_count } } : {}),
    checkinTime: p.check_in_from ?? undefined,
    checkoutTime: p.check_out_until ?? undefined,
  };
  const [hero, ...rest] = p.images;
  return (
    <div className="mx-auto max-w-6xl px-4 py-6 sm:px-6">
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd).replace(/</g, "\\u003c") }} />
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="text-sm text-muted">{propertyTypeLabel(p.property_type)} · {where}</p>
          <h1 className="font-display text-3xl font-semibold">{p.name}</h1>
          <p className="mt-1 flex flex-wrap gap-2 text-sm">
            <span className="rounded-full bg-good-bg px-2.5 py-0.5 font-medium text-green">✓ {t.verified}</span>
            {p.inspected ? <span className="rounded-full bg-tint-teal px-2.5 py-0.5 text-teal">{t.inspected}</span> : null}
            {p.rating ? <span className="rounded-full bg-brand px-2.5 py-0.5 font-semibold text-white">{p.rating.toFixed(1)} · {p.review_count} reviews</span> : null}
          </p>
        </div>
        <SaveButton propertyId={p.id} />
      </div>

      {hero ? (
        <div className="mt-5 grid gap-2 md:grid-cols-4 md:grid-rows-2">
          <img src={hero.url} alt={hero.caption ?? p.name} className="aspect-[4/3] w-full rounded-xl object-cover md:col-span-2 md:row-span-2 md:aspect-auto md:h-full" />
          {rest.slice(0, 4).map((i) => (
            <img key={i.url} src={i.thumb} alt={i.caption ?? ""} loading="lazy" className="hidden aspect-[4/3] w-full rounded-xl object-cover md:block" />
          ))}
        </div>
      ) : null}

      <div className="mt-8 grid gap-10 lg:grid-cols-[1fr_340px]">
        <div className="grid gap-8">
          <section>
            <h2 className="font-display text-xl font-semibold">{t.about}</h2>
            {p.headline ? <p className="mt-2 font-medium">{p.headline}</p> : null}
            <p className="mt-2 whitespace-pre-line leading-relaxed text-ink/90">{p.description}</p>
            {p.amenities.length ? (
              <ul className="mt-4 flex flex-wrap gap-2">
                {p.amenities.map((a) => (
                  <li key={a} className="rounded-full border border-line bg-surface px-3 py-1 text-sm capitalize">{a}</li>
                ))}
              </ul>
            ) : null}
          </section>
          <RoomOffers property={p} />
          <Dining slug={p.slug} outlets={places} t={t} words={orderText(locale)} />
          <Reviews slug={p.slug} />
        </div>
        <aside className="grid h-fit gap-4 text-sm">
          <div className="rounded-xl border border-line bg-surface p-4">
            <p>{t.check_in_from}: <strong>{p.check_in_from?.slice(0, 5) ?? "—"}</strong></p>
            <p>{t.check_out_until}: <strong>{p.check_out_until?.slice(0, 5) ?? "—"}</strong></p>
            <p className="mt-2 text-muted">
              {p.children_allowed ? "👨‍👩‍👧 " + t.families : ""} {p.pets_allowed ? " · 🐾 " + t.pets : ""}
            </p>
            {p.latitude != null ? (
              <a className="mt-3 inline-block text-blue" target="_blank" rel="noopener noreferrer" href={`https://www.openstreetmap.org/?mlat=${p.latitude}&mlon=${p.longitude}#map=15/${p.latitude}/${p.longitude}`}>
                {t.map} ↗
              </a>
            ) : null}
          </div>
          <div className="rounded-xl border border-line bg-surface p-4">
            <p className="font-semibold">{t.cancellation}</p>
            <p className="mt-1 text-muted">{p.policy}</p>
          </div>
          {p.house_rules ? (
            <div className="rounded-xl border border-line bg-surface p-4">
              <p className="font-semibold">{t.house_rules}</p>
              <p className="mt-1 whitespace-pre-line text-muted">{p.house_rules}</p>
            </div>
          ) : null}
          <div className="rounded-xl border border-line bg-surface-2 p-4">
            <p className="font-semibold">{t.supplier}</p>
            <p className="mt-1">{p.supplier.legal_name}</p>
            {p.supplier.registration_number ? <p className="text-muted">Reg. {p.supplier.registration_number}</p> : null}
            <p className="text-muted">{p.supplier.address}</p>
            {p.supplier.phone ? <p className="text-muted">{p.supplier.phone}</p> : null}
            {p.supplier.email ? <p className="text-muted">{p.supplier.email}</p> : null}
            <p className="mt-2 text-xs text-muted">{t.supplier_note}</p>
          </div>
        </aside>
      </div>
    </div>
  );
}
