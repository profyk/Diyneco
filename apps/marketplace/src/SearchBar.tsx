"use client";

import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { Icon } from "@diyneco/shared-ui";

import { API_URL } from "./config";
import { useSession } from "./Session";

type Place = { kind: string; label: string; country: string; city?: string | null; region?: string | null };
type Hit = { slug: string; name: string; city: string | null; country: string };

function iso(offset: number): string {
  const d = new Date();
  d.setDate(d.getDate() + offset);
  return d.toISOString().slice(0, 10);
}

/** Destination with suggestions, dates, guests and "near me" (the position is used for one
 * search and never stored). Everything goes into the URL, so results can be shared. */
export function SearchBar({ initial = {}, compact = false }: { initial?: Record<string, string>; compact?: boolean }) {
  const { t } = useSession();
  const router = useRouter();
  const [where, setWhere] = useState(initial.label ?? initial.q ?? initial.city ?? "");
  const [chosen, setChosen] = useState<Record<string, string>>({});
  const [arrival, setArrival] = useState(initial.arrival ?? "");
  const [departure, setDeparture] = useState(initial.departure ?? "");
  const [adults, setAdults] = useState(initial.adults ?? "2");
  const [children, setChildren] = useState(initial.children ?? "0");
  const [places, setPlaces] = useState<Place[]>([]);
  const [hits, setHits] = useState<Hit[]>([]);
  const [open, setOpen] = useState(false);
  const [locating, setLocating] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    if (timer.current) clearTimeout(timer.current);
    if (where.trim().length < 2 || Object.keys(chosen).length) {
      setPlaces([]);
      setHits([]);
      return;
    }
    timer.current = setTimeout(async () => {
      try {
        const res = await fetch(`${API_URL}/api/v1/marketplace/suggest?q=${encodeURIComponent(where.trim())}`);
        if (res.ok) {
          const data = await res.json();
          setPlaces(data.places);
          setHits(data.properties);
        }
      } catch {
        /* suggestions are optional */
      }
    }, 200);
  }, [where, chosen]);

  const go = (extra: Record<string, string> = {}) => {
    const p = new URLSearchParams();
    const loc = Object.keys(extra).length ? extra : chosen;
    if (Object.keys(loc).length) for (const [k, v] of Object.entries(loc)) p.set(k, v);
    else if (where.trim()) p.set("q", where.trim());
    if (arrival && departure && departure > arrival) {
      p.set("arrival", arrival);
      p.set("departure", departure);
    }
    p.set("adults", adults);
    if (children !== "0") p.set("children", children);
    router.push(`/search?${p}`);
  };

  const nearMe = () => {
    if (!navigator.geolocation) return setProblem(t.location_denied);
    setLocating(true);
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setLocating(false);
        go({ lat: pos.coords.latitude.toFixed(4), lng: pos.coords.longitude.toFixed(4), radius_km: "50", label: t.near_me });
      },
      () => {
        setLocating(false);
        setProblem(t.location_denied);
      },
      { enableHighAccuracy: false, timeout: 10000, maximumAge: 300000 },
    );
  };

  const pick = (pl: Place) => {
    const loc: Record<string, string> = { country: pl.country };
    if (pl.city) loc.city = pl.city;
    else if (pl.region) loc.region = pl.region;
    setChosen(loc);
    setWhere(pl.label);
    setOpen(false);
  };

  const field = "h-12 w-full rounded-xl border border-line bg-surface px-3 text-ink outline-none focus:border-blue";
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        go();
      }}
      className={`grid grid-cols-2 gap-3 rounded-3xl border border-line bg-surface p-4 shadow-float ${compact ? "md:grid-cols-[2fr_1fr_1fr_0.7fr_0.7fr_auto]" : "md:grid-cols-[2.2fr_1fr_1fr_0.7fr_0.7fr_auto]"}`}
      role="search"
    >
      <div className="relative max-md:col-span-2">
        <label className="mb-1 block text-xs font-medium text-muted" htmlFor="where">
          {t.where}
        </label>
        <input
          id="where"
          className={field}
          placeholder={t.where_ph}
          autoComplete="off"
          value={where}
          onChange={(e) => {
            setWhere(e.target.value);
            setChosen({});
            setOpen(true);
          }}
          onFocus={() => setOpen(true)}
          onBlur={() => setTimeout(() => setOpen(false), 150)}
          role="combobox"
          aria-expanded={open && (places.length > 0 || hits.length > 0)}
          aria-controls="where-list"
        />
        {open && (places.length > 0 || hits.length > 0) ? (
          <ul id="where-list" role="listbox" className="absolute left-0 right-0 top-full z-20 mt-1 max-h-72 overflow-auto rounded-xl border border-line bg-surface py-1 text-ink shadow-float">
            {places.map((pl) => (
              <li key={`${pl.kind}-${pl.label}`}>
                <button type="button" role="option" aria-selected="false" className="flex w-full items-center gap-2 px-3 py-2 text-left hover:bg-surface-2" onMouseDown={() => pick(pl)}>
                  <Icon name="pin" className="size-4 shrink-0 text-muted" />
                  <span>{pl.label}</span>
                </button>
              </li>
            ))}
            {hits.map((h) => (
              <li key={h.slug}>
                <button type="button" role="option" aria-selected="false" className="flex w-full items-center gap-2 px-3 py-2 text-left hover:bg-surface-2" onMouseDown={() => router.push(`/stay/${h.slug}`)}>
                  <Icon name="building" className="size-4 shrink-0 text-muted" />
                  <span>
                    {h.name}
                    <span className="text-muted"> · {h.city ?? h.country}</span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
        ) : null}
      </div>
      <div>
        <label className="mb-1 block text-xs font-medium text-muted" htmlFor="arrival">
          {t.check_in}
        </label>
        <input id="arrival" type="date" min={iso(0)} className={field} value={arrival} onChange={(e) => setArrival(e.target.value)} />
      </div>
      <div>
        <label className="mb-1 block text-xs font-medium text-muted" htmlFor="departure">
          {t.check_out}
        </label>
        <input id="departure" type="date" min={arrival || iso(1)} className={field} value={departure} onChange={(e) => setDeparture(e.target.value)} />
      </div>
      <div>
        <label className="mb-1 block text-xs font-medium text-muted" htmlFor="adults">
          {t.adults}
        </label>
        <input id="adults" type="number" min={1} max={20} className={field} value={adults} onChange={(e) => setAdults(e.target.value)} />
      </div>
      <div>
        <label className="mb-1 block text-xs font-medium text-muted" htmlFor="children">
          {t.children}
        </label>
        <input id="children" type="number" min={0} max={20} className={field} value={children} onChange={(e) => setChildren(e.target.value)} />
      </div>
      <div className="flex items-end gap-2 max-md:col-span-2">
        <button type="submit" className="h-12 flex-1 rounded-xl bg-brand px-6 font-semibold text-on-brand hover:opacity-90">
          {t.search}
        </button>
        <button type="button" onClick={nearMe} className="h-12 rounded-xl border border-line px-3 text-sm text-ink hover:bg-surface-2" title={t.near_me}>
          {locating ? "…" : <Icon name="pin" className="size-5" />}
          <span className="sr-only">{t.near_me}</span>
        </button>
      </div>
      {problem ? <p className="col-span-2 md:col-span-6 text-sm text-crit" role="alert">{problem}</p> : null}
    </form>
  );
}
