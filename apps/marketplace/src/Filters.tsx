"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";

import { AMENITIES, CATEGORIES } from "./categories";
import { categoryName } from "./i18n";
import { useSession } from "./Session";

type Facets = { property_types: { value: string; count: number }[]; countries: { value: string; name?: string | null; count: number }[]; cities: { value: string; count: number }[] };

/** Every filter writes to the URL: results are shareable and the back button works. */
export function Filters({ facets, currencies }: { facets: Facets; currencies: string[] }) {
  const { t, locale } = useSession();
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const [open, setOpen] = useState(false);
  const set = (mutate: (p: URLSearchParams) => void) => {
    const p = new URLSearchParams(params.toString());
    mutate(p);
    p.delete("page");
    router.push(`${pathname}?${p}`);
  };
  const types = params.getAll("types");
  const amenities = params.getAll("amenities");
  const toggleCategory = (keyTypes: readonly string[]) =>
    set((p) => {
      const on = keyTypes.every((x) => types.includes(x));
      p.delete("types");
      const next = on ? types.filter((x) => !keyTypes.includes(x)) : [...new Set([...types, ...keyTypes])];
      next.forEach((x) => p.append("types", x));
    });
  const count = (keyTypes: readonly string[]) =>
    facets.property_types.filter((f) => keyTypes.includes(f.value)).reduce((a, f) => a + f.count, 0);

  const panel = (
    <div className="grid gap-5 text-sm">
      <div>
        <label className="mb-1 block font-semibold" htmlFor="sort">
          {t.sort}
        </label>
        <select id="sort" className="w-full rounded-lg border border-line bg-surface px-3 py-2" value={params.get("sort") ?? ""} onChange={(e) => set((p) => (e.target.value ? p.set("sort", e.target.value) : p.delete("sort")))}>
          <option value="">{t.sort_recommended}</option>
          <option value="price_asc">{t.sort_price_asc}</option>
          <option value="price_desc">{t.sort_price_desc}</option>
          <option value="rating">Guest rating</option>
          {params.get("lat") ? <option value="distance">{t.sort_distance}</option> : null}
        </select>
      </div>
      <fieldset>
        <legend className="mb-2 font-semibold">{t.type}</legend>
        <div className="grid gap-1.5">
          {CATEGORIES.map((c) => (
            <label key={c.key} className="flex items-center gap-2">
              <input type="checkbox" checked={c.types.every((x) => types.includes(x))} onChange={() => toggleCategory(c.types)} />
              <span aria-hidden>{c.icon}</span> {categoryName(locale, c.key)}
              <span className="ml-auto text-xs text-muted">{count(c.types) || ""}</span>
            </label>
          ))}
        </div>
      </fieldset>
      <div>
        <label className="mb-1 block font-semibold" htmlFor="country">
          {t.country}
        </label>
        <select id="country" className="w-full rounded-lg border border-line bg-surface px-3 py-2" value={params.get("country") ?? ""} onChange={(e) => set((p) => { p.delete("city"); return e.target.value ? p.set("country", e.target.value) : p.delete("country"); })}>
          <option value="">{t.any_country}</option>
          {facets.countries.map((c) => (
            <option key={c.value} value={c.value}>
              {c.name ?? c.value} ({c.count})
            </option>
          ))}
        </select>
      </div>
      {facets.cities.length ? (
        <div>
          <label className="mb-1 block font-semibold" htmlFor="city">
            {t.city}
          </label>
          <select id="city" className="w-full rounded-lg border border-line bg-surface px-3 py-2" value={params.get("city") ?? ""} onChange={(e) => set((p) => (e.target.value ? p.set("city", e.target.value) : p.delete("city")))}>
            <option value="">—</option>
            {facets.cities.map((c) => (
              <option key={c.value} value={c.value}>
                {c.value} ({c.count})
              </option>
            ))}
          </select>
        </div>
      ) : null}
      {currencies.length === 1 ? (
        <fieldset>
          <legend className="mb-1 font-semibold">
            {t.price} ({currencies[0]})
          </legend>
          <form
            className="flex gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              const f = new FormData(e.currentTarget);
              set((p) => {
                p.set("currency", currencies[0] ?? "");
                for (const k of ["price_min", "price_max"]) {
                  const v = String(f.get(k) ?? "").trim();
                  if (v) p.set(k, String(Math.round(Number(v) * 100)));
                  else p.delete(k);
                }
              });
            }}
          >
            <input name="price_min" inputMode="numeric" placeholder={t.min} defaultValue={params.get("price_min") ? Number(params.get("price_min")) / 100 : ""} className="w-full rounded-lg border border-line px-2 py-1.5" aria-label={t.min} />
            <input name="price_max" inputMode="numeric" placeholder={t.max} defaultValue={params.get("price_max") ? Number(params.get("price_max")) / 100 : ""} className="w-full rounded-lg border border-line px-2 py-1.5" aria-label={t.max} />
            <button className="rounded-lg border border-line px-2">→</button>
          </form>
        </fieldset>
      ) : null}
      <fieldset>
        <legend className="mb-2 font-semibold">{t.amenities}</legend>
        <div className="flex flex-wrap gap-1.5">
          {AMENITIES.map((a) => {
            const on = amenities.includes(a);
            return (
              <button
                key={a}
                type="button"
                aria-pressed={on}
                onClick={() => set((p) => { p.delete("amenities"); (on ? amenities.filter((x) => x !== a) : [...amenities, a]).forEach((x) => p.append("amenities", x)); })}
                className={`rounded-full border px-2.5 py-1 text-xs ${on ? "border-blue bg-tint text-blue" : "border-line bg-surface"}`}
              >
                {a}
              </button>
            );
          })}
        </div>
      </fieldset>
      <div className="grid gap-1.5">
        {(["children_allowed", "pets_allowed"] as const).map((k) => (
          <label key={k} className="flex items-center gap-2">
            <input type="checkbox" checked={params.get(k) === "true"} onChange={(e) => set((p) => (e.target.checked ? p.set(k, "true") : p.delete(k)))} />
            {k === "children_allowed" ? t.families : t.pets}
          </label>
        ))}
      </div>
      <button type="button" className="text-left text-sm text-blue hover:underline" onClick={() => router.push(pathname)}>
        {t.clear}
      </button>
    </div>
  );
  return (
    <>
      <button type="button" className="mb-3 w-full rounded-lg border border-line bg-surface px-3 py-2 text-sm font-medium lg:hidden" onClick={() => setOpen(!open)} aria-expanded={open}>
        {t.filters}
      </button>
      <aside className={`${open ? "block" : "hidden"} rounded-[var(--radius-card)] border border-line bg-surface p-4 lg:block`}>{panel}</aside>
    </>
  );
}
