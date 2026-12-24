import { categoryName } from "@words/i18n";
import { CATEGORIES } from "@words/categories";
import * as Location from "expo-location";
import { useRouter } from "expo-router";
import { useEffect, useState } from "react";

import { PropertyCard } from "@/features/property-card";
import { call, query, type Schemas } from "@/lib/api";
import { addDays, today } from "@/lib/dates";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { Button, Card, Chip, DateField, Input, Loading, Notice, Screen, Stepper, Strip, T, Wrap } from "@/ui";

type Search = { q?: string; country?: string; region?: string; city?: string; types?: string; arrival?: string; departure?: string; adults?: string; children?: string; lat?: string; lng?: string; page?: string };

export default function Explore() {
  const { t, w, locale } = useSession();
  const router = useRouter();
  const [text, setText] = useState("");
  const [place, setPlace] = useState<Schemas["Place"] | null>(null);
  const [near, setNear] = useState<{ lat: string; lng: string } | null>(null);
  const [type, setType] = useState<string | null>(null);
  const [arrival, setArrival] = useState(addDays(today(), 1));
  const [departure, setDeparture] = useState(addDays(today(), 2));
  const [adults, setAdults] = useState(2);
  const [children, setChildren] = useState(0);
  const [hints, setHints] = useState<Schemas["SuggestOut"] | null>(null);
  const [search, setSearch] = useState<Search | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [finding, setFinding] = useState(false);
  const featured = useApi<Schemas["CardList"]>(search ? null : "/marketplace/featured");
  const results = useApi<Schemas["SearchOut"]>(search ? query("/marketplace/search", search) : null);

  useEffect(() => {
    if (text.trim().length < 2 || place) return setHints(null);
    let live = true;
    const timer = setTimeout(() => {
      call<Schemas["SuggestOut"]>("GET", query("/marketplace/suggest", { q: text.trim() })).then((r) => live && setHints(r)).catch(() => undefined);
    }, 250);
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [text, place]);

  const dates = { arrival, departure, adults: String(adults), children: String(children) };
  const go = (kind = type, spot = near) => {
    const where = spot ? spot : place ? { country: place.country, region: place.region ?? undefined, city: place.city ?? undefined } : { q: text.trim() || undefined };
    const types = CATEGORIES.find((c) => c.key === kind)?.types.join(",");
    setHints(null);
    setSearch({ ...where, types, ...dates });
  };
  const locate = async () => {
    setFinding(true);
    setProblem(null);
    try {
      const p = await Location.requestForegroundPermissionsAsync();
      if (!p.granted) return setProblem(t.location_denied);
      const at = await Location.getCurrentPositionAsync({ accuracy: Location.Accuracy.Low });
      // About a kilometre: enough to search, without sending an exact position.
      const spot = { lat: at.coords.latitude.toFixed(2), lng: at.coords.longitude.toFixed(2) };
      setNear(spot);
      setText("");
      setPlace(null);
      go(type, spot);
    } catch {
      setProblem(t.location_denied);
    } finally {
      setFinding(false);
    }
  };
  const pages = results.data ? Math.ceil(results.data.total / results.data.page_size) : 0;
  const page = results.data?.page ?? 1;
  return (
    <Screen top onRefresh={search ? results.reload : featured.reload}>
      <T kind="title">{t.hero_title}</T>
      <Card>
        <Input label={t.where} placeholder={near ? t.near_me : t.where_ph} value={text} onChangeText={(x) => { setText(x); setPlace(null); setNear(null); }} returnKeyType="search" onSubmitEditing={() => go()} autoCorrect={false} />
        {hints ? (
          <Wrap>
            {hints.places.map((p) => <Chip key={p.label} title={p.label} onPress={() => { setPlace(p); setText(p.label); setHints(null); }} />)}
            {hints.properties.map((p) => <Chip key={p.slug} title={p.name} onPress={() => router.push({ pathname: "/property/[slug]", params: { slug: p.slug, ...dates } })} />)}
          </Wrap>
        ) : null}
        <DateField label={t.check_in} value={arrival} onChange={(d) => { setArrival(d); if (departure <= d) setDeparture(addDays(d, 1)); }} />
        <DateField label={t.check_out} value={departure} min={addDays(arrival, 1)} onChange={setDeparture} />
        <Stepper label={t.adults} value={adults} min={1} max={20} onChange={setAdults} />
        <Stepper label={t.children} value={children} min={0} max={20} onChange={setChildren} />
        <Button icon="search" title={t.search} onPress={() => go()} />
        <Button tone="plain" icon="locate-outline" title={finding ? t.locating : t.near_me} busy={finding} onPress={locate} />
        <Notice text={problem} />
      </Card>
      <Button tone="secondary" icon="qr-code-outline" title={w.scan} onPress={() => router.push("/scan")} />
      <Strip>{CATEGORIES.map((c) => <Chip key={c.key} title={`${c.icon} ${categoryName(locale, c.key)}`} on={type === c.key} onPress={() => { const k = type === c.key ? null : c.key; setType(k); go(k); }} />)}</Strip>
      {search ? (
        <>
          {results.data ? <T kind="heading">{results.data.total} {t.results}</T> : <Loading problem={results.problem} retry={results.reload} />}
          {results.data && !results.data.total ? <T kind="muted">{t.no_results}</T> : null}
          {results.data?.data.map((p) => <PropertyCard key={p.id} p={p} dates={dates} />)}
          {pages > 1 ? (
            <Wrap>
              <Chip title="‹" disabled={page <= 1} onPress={() => setSearch({ ...search, page: String(page - 1) })} />
              <T style={{ alignSelf: "center" }}>{page} / {pages}</T>
              <Chip title="›" disabled={page >= pages} onPress={() => setSearch({ ...search, page: String(page + 1) })} />
            </Wrap>
          ) : null}
        </>
      ) : featured.data ? featured.data.data.map((p) => <PropertyCard key={p.id} p={p} dates={dates} />) : <Loading problem={featured.problem} retry={featured.reload} />}
    </Screen>
  );
}
