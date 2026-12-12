import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { type Query, property } from "@/api";
import { BookingForm } from "@/BookingForm";

export const metadata: Metadata = { title: "Book", robots: { index: false, follow: false } };

export default async function Book({ searchParams }: { searchParams: Promise<Query> }) {
  const sp = await searchParams;
  const s = (k: string) => (typeof sp[k] === "string" ? (sp[k] as string) : "");
  if (!s("slug") || !s("arrival") || !s("departure")) notFound();
  const p = await property(s("slug"), { arrival: s("arrival"), departure: s("departure"), adults: s("adults") || "2", children: s("children") || "0" });
  if (!p) notFound();
  const query = { room_type_id: s("room_type_id"), arrival: s("arrival"), departure: s("departure"), adults: s("adults") || "2", children: s("children") || "0", slug: s("slug") };
  return (
    <div className="mx-auto max-w-6xl px-4 py-8 sm:px-6">
      <BookingForm property={p} query={query} />
    </div>
  );
}
