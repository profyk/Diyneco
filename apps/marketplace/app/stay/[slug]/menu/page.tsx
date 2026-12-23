import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { menu, property } from "@/api";
import { currentLocale } from "@/locale";
import { MenuView } from "@/ordering/Menu";
import { orderText } from "@/ordering/text";

type Props = { params: Promise<{ slug: string }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const p = await property((await params).slug, {});
  return p ? { title: `Menu, ${p.name}`, description: `Dishes and drinks at ${p.name}, with prices.` } : { title: "Not found", robots: { index: false } };
}

/** The menu for anyone deciding where to eat; guests order from their table or their stay. */
export default async function MenuPage({ params }: Props) {
  const { slug } = await params;
  const locale = await currentLocale();
  const [p, m] = await Promise.all([property(slug, {}), menu(slug)]);
  if (!p || !m || !m.categories.length) notFound();
  return (
    <div className="mx-auto max-w-3xl px-4 py-8">
      <Link href={`/stay/${p.slug}`} className="text-sm text-blue">{p.name}</Link>
      <h1 className="mb-5 mt-1 font-display text-2xl font-semibold">{orderText(locale).menu}</h1>
      <MenuView menu={m} locale={locale} />
    </div>
  );
}
