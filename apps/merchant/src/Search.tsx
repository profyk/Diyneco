"use client";

import { ok } from "@diyneco/api-client";
import { CommandSearch, type SearchHit } from "@diyneco/shared-ui";
import { useQuery } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useDeferredValue, useState } from "react";

import { useSession } from "./session";

/**
 * Ctrl+K (or ⌘K) search across screens, rooms, guests in house and guest records. Results come
 * only from endpoints the person may already read; nothing is fetched until they type.
 */
export function Search({ pages }: { pages: { href: string; label: string }[] }) {
  const { api, can } = useSession();
  const router = useRouter();
  const [typed, setTyped] = useState<string | null>(null);
  const open = typed !== null;
  const term = useDeferredValue(typed ?? "");

  const rooms = useQuery({
    queryKey: ["rooms", "all"],
    queryFn: () => ok(api.GET("/api/v1/rooms", { params: { query: { limit: 200 } } })),
    enabled: open && can("rooms.read"),
  });
  const inHouse = useQuery({
    queryKey: ["stays", "inhouse"],
    queryFn: () => ok(api.GET("/api/v1/stays", { params: { query: { status: "active", limit: 200 } } })),
    enabled: open && can("stays.read"),
  });
  const guests = useQuery({
    queryKey: ["guests", term],
    queryFn: () => ok(api.GET("/api/v1/guests", { params: { query: { q: term, limit: 8 } } })),
    enabled: open && can("guests.read") && term.length >= 2,
  });

  const hits: SearchHit[] = [];
  if (term) {
    for (const p of pages.filter((x) => x.label.toLowerCase().includes(term)).slice(0, 5)) {
      hits.push({ key: `p${p.href}`, group: "Go to", title: p.label, href: p.href });
    }
    for (const s of (inHouse.data?.data ?? [])
      .filter((s) => s.room.number.toLowerCase().startsWith(term) || s.guest.name.toLowerCase().includes(term))
      .slice(0, 6)) {
      hits.push({
        key: `s${s.id}`,
        group: "In house",
        title: `Room ${s.room.number} · ${s.guest.name}`,
        detail: `until ${s.departure_date}`,
        href: `/stays/${s.id}`,
      });
    }
    for (const r of (rooms.data?.data ?? []).filter((r) => r.number.toLowerCase().startsWith(term)).slice(0, 5)) {
      hits.push({ key: `r${r.id}`, group: "Rooms", title: `Room ${r.number}`, detail: `${r.room_type.name} · ${r.status.replace(/_/g, " ")}`, href: "/rooms" });
    }
    for (const g of guests.data?.data ?? []) {
      if (g.anonymised) continue;
      hits.push({ key: `g${g.id}`, group: "Guests", title: g.name, detail: g.email ?? g.phone ?? undefined, href: `/guests?q=${encodeURIComponent(g.name)}` });
    }
  }

  return (
    <CommandSearch
      label="Search rooms, guests, screens"
      placeholder="Room number, guest name or a screen"
      hint="Type a room number, a guest's name or a screen such as Housekeeping."
      hits={hits}
      loading={guests.isFetching}
      onTerm={setTyped}
      onGo={(href) => router.push(href)}
    />
  );
}
