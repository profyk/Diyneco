import { Image } from "expo-image";
import { Stack, useLocalSearchParams, useRouter } from "expo-router";
import { useEffect, useState } from "react";
import { FlatList, Linking, useWindowDimensions } from "react-native";

import type { Dates } from "@/features/property-card";
import { call, query, type Schemas } from "@/lib/api";
import { addDays, today } from "@/lib/dates";
import { formatMoney, type Money } from "@/lib/money";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { Button, Card, DateField, Loading, Notice, Row, Screen, Stepper, T } from "@/ui";

type Page = Schemas["PropertyPage"];
export type StayQuote = { bookable: boolean; total: Money; problems: { message: string }[]; nights: { date: string; total: Money }[]; charges: { name: string; amount: Money }[] };

export default function Property() {
  const { customer, t, locale } = useSession();
  const router = useRouter();
  const q = useLocalSearchParams<{ slug: string } & Dates>();
  const { width } = useWindowDimensions();
  const arrival = q.arrival ?? addDays(today(), 1);
  const departure = q.departure ?? addDays(arrival, 1);
  const adults = Number(q.adults ?? 2);
  const children = Number(q.children ?? 0);
  const base = `/marketplace/properties/${encodeURIComponent(q.slug)}`;
  const { data: p, problem, reload } = useApi<Page>(query(base, { arrival, departure, adults, children }));
  const outlets = useApi<Schemas["OutletList"]>(`${base}/outlets`).data?.data ?? [];
  const saved = useApi<Schemas["FavouriteList"]>(customer ? "/customer/favourites" : null);
  const [liked, setLiked] = useState<boolean | null>(null);
  const [name, setName] = useState("");
  useEffect(() => {
    if (p) setName(p.name);
  }, [p]);
  const isSaved = liked ?? Boolean(p && saved.data?.data.some((x) => x.id === p.id));
  const save = async () => {
    if (!p) return;
    if (!customer) return router.push({ pathname: "/auth" });
    setLiked(!isSaved);
    await call(isSaved ? "DELETE" : "PUT", `/customer/favourites/${p.id}`).catch(() => setLiked(isSaved));
  };
  const size = Math.min(width, 720) - 32;
  return (
    <Screen onRefresh={reload}>
      <Stack.Screen options={{ title: name }} />
      {p ? (
        <>
          <FlatList horizontal pagingEnabled showsHorizontalScrollIndicator={false} data={p.images} keyExtractor={(i) => i.url} renderItem={({ item }) => <Image source={item.url} accessibilityLabel={item.caption ?? p.name} style={{ width: size, height: size * 0.66, borderRadius: 16 }} contentFit="cover" />} />
          <T kind="title">{p.name}</T>
          <T kind="muted">{[p.address_line, p.suburb, p.city, p.country_name].filter(Boolean).join(", ")}</T>
          <T kind="small">{[p.verified && `✓ ${t.verified}`, p.inspected && t.inspected, p.rating && `★ ${p.rating} (${p.review_count})`].filter(Boolean).join(" · ")}</T>
          <Button tone="secondary" icon={isSaved ? "heart" : "heart-outline"} title={t.favourites} onPress={save} />
        </>
      ) : null}
      <Notice text={p ? problem : null} />
      <Card>
        <DateField label={t.check_in} value={arrival} onChange={(d) => router.setParams({ arrival: d, departure: departure <= d ? addDays(d, 1) : departure })} />
        <DateField label={t.check_out} value={departure} min={addDays(arrival, 1)} onChange={(d) => router.setParams({ arrival, departure: d })} />
        <Stepper label={t.adults} value={adults} min={1} max={20} onChange={(n) => router.setParams({ adults: String(n) })} />
        <Stepper label={t.children} value={children} min={0} max={20} onChange={(n) => router.setParams({ children: String(n) })} />
      </Card>
      {!p ? <Loading problem={problem} retry={reload} /> : (
        <>
          <T kind="heading">{t.rooms}</T>
          {p.room_types.map((r) => {
            const quote = r.quote as StayQuote | null;
            return (
              <Card key={r.id}>
                {r.images[0] ? <Image source={r.images[0]} accessibilityLabel={r.name} style={{ width: "100%", height: 170, borderRadius: 12 }} contentFit="cover" /> : null}
                <T kind="strong">{r.name}</T>
                {r.capacity ? <T kind="muted">{t.sleeps} {r.capacity}{r.size_m2 ? ` · ${r.size_m2} m²` : ""}</T> : null}
                {r.description ? <T>{r.description}</T> : null}
                {r.amenities.length ? <T kind="small">{r.amenities.join(" · ")}</T> : null}
                {quote?.bookable ? (
                  <>
                    <Row strong label={t.total_stay} value={formatMoney(quote.total, locale)} />
                    <Button title={t.book} onPress={() => router.push({ pathname: "/book", params: { slug: p.slug, room: r.id, arrival, departure, adults: String(adults), children: String(children) } })} />
                  </>
                ) : <Notice tone="warn" text={quote?.problems[0]?.message ?? t.sold_out} />}
              </Card>
            );
          })}
          {outlets.length ? <T kind="heading">{t.dining}</T> : null}
          {outlets.map((o) => (
            <Card key={o.id}>
              <T kind="strong">{o.name}</T>
              {o.description ? <T kind="muted">{o.description}</T> : null}
              <Button tone="secondary" title={t.reserve_table} onPress={() => router.push({ pathname: "/reserve", params: { slug: p.slug, outlet: o.id } })} />
            </Card>
          ))}
          {outlets.length ? <Button tone="plain" title="Menu" onPress={() => router.push({ pathname: "/menu/[slug]", params: { slug: p.slug } })} /> : null}
          {p.description ? <Card><T kind="heading">{t.about}</T><T>{p.description}</T></Card> : null}
          <Card>
            {p.amenities.length ? <T>{t.amenities}: {p.amenities.join(", ")}</T> : null}
            {p.check_in_from ? <T>{t.check_in_from} {p.check_in_from.slice(0, 5)}</T> : null}
            {p.check_out_until ? <T>{t.check_out_until} {p.check_out_until.slice(0, 5)}</T> : null}
            <T kind="strong">{t.cancellation}</T>
            <T>{p.policy}</T>
            {p.house_rules ? <><T kind="strong">{t.house_rules}</T><T>{p.house_rules}</T></> : null}
            {p.latitude != null && p.longitude != null ? <Button tone="secondary" icon="map-outline" title={t.map} onPress={() => void Linking.openURL(`https://www.google.com/maps/search/?api=1&query=${p.latitude},${p.longitude}`)} /> : null}
          </Card>
          <Card>
            <T kind="strong">{t.supplier}</T>
            <T>{p.supplier.legal_name}{p.supplier.registration_number ? ` (${p.supplier.registration_number})` : ""}</T>
            <T kind="muted">{[p.supplier.address, p.supplier.phone, p.supplier.email].filter(Boolean).join("\n")}</T>
            <T kind="small">{t.supplier_note}</T>
          </Card>
        </>
      )}
    </Screen>
  );
}
