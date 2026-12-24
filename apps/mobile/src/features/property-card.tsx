import { Image } from "expo-image";
import { useRouter } from "expo-router";
import { View } from "react-native";

import type { Schemas } from "@/lib/api";
import { formatMoney } from "@/lib/money";
import { useSession } from "@/lib/session";
import { Card, T } from "@/ui";

export type Dates = { arrival?: string; departure?: string; adults?: string; children?: string };

export function PropertyCard({ p, dates }: { p: Schemas["PropertyCard"]; dates?: Dates }) {
  const { t, locale } = useSession();
  const router = useRouter();
  const where = [p.suburb, p.city, p.country_name].filter(Boolean).join(", ");
  return (
    <Card label={`${p.name}, ${where}`} onPress={() => router.push({ pathname: "/property/[slug]", params: { slug: p.slug, ...dates } })}>
      {p.image ? <Image source={p.image} style={{ width: "100%", height: 180, borderRadius: 12 }} contentFit="cover" accessible={false} /> : null}
      <T kind="heading">{p.name}</T>
      <T kind="muted">{where}{p.distance_km != null ? ` · ${p.distance_km} ${t.km_away}` : ""}</T>
      <View style={{ flexDirection: "row", justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
        <T kind="small">{[p.verified && `✓ ${t.verified}`, p.rating && `★ ${p.rating} (${p.review_count})`].filter(Boolean).join(" · ")}</T>
        {p.stay ? <T kind="strong">{formatMoney(p.stay.total, locale)} {t.total_stay}</T> : p.from_price ? <T kind="strong">{t.stays_from} {formatMoney(p.from_price, locale)} {t.per_night}</T> : null}
      </View>
    </Card>
  );
}
