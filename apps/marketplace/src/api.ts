/** Server-side reads from the public marketplace API (D106). Search results with dates are
 * never cached (availability changes); other reads are cached for a minute. */
import type { components } from "@diyneco/api-client";

import { API_URL } from "./config";

export type SearchResult = components["schemas"]["SearchOut"];
export type Card = components["schemas"]["PropertyCard"];
export type Property = components["schemas"]["PropertyPage"];
export type Destination = components["schemas"]["Destination"];
export type Money = components["schemas"]["Money"];

export type Query = Record<string, string | string[] | undefined>;

function qs(query: Query): string {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(query)) {
    if (v === undefined || v === "") continue;
    for (const x of Array.isArray(v) ? v : [v]) if (x !== "") p.append(k, x);
  }
  const s = p.toString();
  return s ? `?${s}` : "";
}

async function get<T>(path: string, query: Query = {}, fresh = false): Promise<T | null> {
  try {
    const res = await fetch(`${API_URL}/api/v1${path}${qs(query)}`, fresh ? { cache: "no-store" } : { next: { revalidate: 60 } });
    if (!res.ok) return null;
    return (await res.json()) as T;
  } catch {
    return null;
  }
}

export function search(query: Query): Promise<SearchResult | null> {
  return get<SearchResult>("/marketplace/search", query, Boolean(query.arrival) || Boolean(query.lat));
}

export function property(slug: string, query: Query): Promise<Property | null> {
  return get<Property>(`/marketplace/properties/${encodeURIComponent(slug)}`, query, Boolean(query.arrival));
}

export type Outlet = components["schemas"]["OutletOut"];

/** A property's restaurants, bars and other places that take reservations. */
export async function outlets(slug: string): Promise<Outlet[]> {
  return (await get<{ data: Outlet[] }>(`/marketplace/properties/${encodeURIComponent(slug)}/outlets`))?.data ?? [];
}

export type PublicMenu = components["schemas"]["GuestMenu"];

/** The menu anyone may read before choosing where to eat (D120). */
export function menu(slug: string): Promise<PublicMenu | null> {
  return get<PublicMenu>(`/marketplace/properties/${encodeURIComponent(slug)}/menu`);
}

export async function destinations(country?: string): Promise<Destination[]> {
  return (await get<{ data: Destination[] }>("/marketplace/destinations", { country }))?.data ?? [];
}

export function formatMoney(m: Money | null | undefined, locale = "en"): string {
  if (!m) return "";
  const digits = ["JPY", "KRW", "UGX", "RWF", "XAF", "XOF", "KMF", "MGA", "BIF", "DJF", "GNF", "VUV", "CLP", "PYG"].includes(m.currency) ? 0 : 2;
  try {
    return new Intl.NumberFormat(locale, { style: "currency", currency: m.currency, maximumFractionDigits: digits }).format(
      m.amount_minor / 10 ** digits,
    );
  } catch {
    return `${m.currency} ${(m.amount_minor / 10 ** digits).toFixed(digits)}`;
  }
}

export async function featured(): Promise<Card[]> {
  return (await get<{ data: Card[] }>("/marketplace/featured"))?.data ?? [];
}
