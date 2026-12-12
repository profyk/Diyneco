import type { MetadataRoute } from "next";

import { destinations, search } from "@/api";
import { SITE_URL } from "@/config";

export const revalidate = 3600;

/** Only verified, live listings and their destinations (brief section 19). */
export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  const places = await destinations();
  const countries = [...new Set(places.map((p) => p.country))];
  const out: MetadataRoute.Sitemap = [{ url: SITE_URL, changeFrequency: "daily", priority: 1 }];
  for (const c of countries) out.push({ url: `${SITE_URL}/destinations/${c}`, changeFrequency: "daily", priority: 0.8 });
  for (const p of places) if (p.city) out.push({ url: `${SITE_URL}/destinations/${p.country}/${encodeURIComponent(p.city)}`, changeFrequency: "daily", priority: 0.7 });
  for (let page = 1; page <= 25; page++) {
    const r = await search({ page: String(page) });
    if (!r || r.data.length === 0) break;
    for (const p of r.data) out.push({ url: `${SITE_URL}/stay/${p.slug}`, changeFrequency: "weekly", priority: 0.6 });
    if (page * r.page_size >= r.total) break;
  }
  return out;
}
