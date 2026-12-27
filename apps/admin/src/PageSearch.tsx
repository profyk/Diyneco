"use client";

import { ok } from "@diyneco/api-client";
import { CommandSearch, type SearchHit } from "@diyneco/shared-ui";
import { useQuery } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { label } from "./common";
import { useSession } from "./session";

/** Ctrl+K across the screens and hotels this person may open. */
export function PageSearch({ pages }: { pages: { href: string; label: string }[] }) {
  const { api, can } = useSession();
  const router = useRouter();
  const [term, setTerm] = useState<string | null>(null);
  const reads = can("platform.tenants.read");
  const hotels = useQuery({ queryKey: ["hotels"], queryFn: () => ok(api.GET("/api/v1/admin/hotels")), enabled: term !== null && reads });
  const hits: SearchHit[] = !term
    ? []
    : [
        ...pages.filter((p) => p.label.toLowerCase().includes(term)).map((p) => ({ key: p.href, group: "Go to", title: p.label, href: p.href })),
        ...(hotels.data?.data ?? [])
          .filter((h) => h.name.toLowerCase().includes(term) || h.code.toLowerCase().includes(term))
          .slice(0, 8)
          .map((h) => ({ key: h.id, group: "Hotels", title: h.name, detail: `${h.code} · ${label(h.status)}`, href: `/hotels/${h.id}` })),
      ];
  return (
    <CommandSearch
      label={reads ? "Search hotels and screens" : "Search screens"}
      placeholder={reads ? "Hotel name, Hotel ID or a screen" : "A screen, such as Verification"}
      hint={reads ? "Type a hotel's name, its Hotel ID or a screen such as Billing." : "Type the name of a screen."}
      hits={hits}
      loading={hotels.isFetching}
      onTerm={setTerm}
      onGo={(href) => router.push(href)}
    />
  );
}
