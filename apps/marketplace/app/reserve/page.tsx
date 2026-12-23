import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { type Query, outlets, property } from "@/api";
import { ReserveForm } from "@/dining/ReserveForm";

export const metadata: Metadata = { title: "Reserve a table", robots: { index: false, follow: false } };

export default async function Reserve({ searchParams }: { searchParams: Promise<Query> }) {
  const sp = await searchParams;
  const s = (k: string) => (typeof sp[k] === "string" ? (sp[k] as string) : "");
  if (!s("slug") || !s("outlet")) notFound();
  const [p, places] = await Promise.all([property(s("slug"), {}), outlets(s("slug"))]);
  const outlet = places.find((o) => o.id === s("outlet"));
  if (!p || !outlet) notFound();
  return (
    <div className="mx-auto max-w-3xl px-4 py-8 sm:px-6">
      <ReserveForm slug={p.slug} property={p.name} outlet={outlet} start={{ date: s("date"), party: s("party"), time: s("time"), table: s("table") }} />
    </div>
  );
}
