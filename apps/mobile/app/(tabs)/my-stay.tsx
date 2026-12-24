import { orderText } from "@words/ordering/text";
import { useLocalSearchParams, useRouter } from "expo-router";
import { useEffect, useState } from "react";

import { Stay } from "@/features/stay";
import { call, problemText, type Schemas } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { Button, Card, Chip, Input, Loading, Notice, Screen, SignInNeeded, Strip, T } from "@/ui";

type MyStays = Schemas["MyStays"];

export default function MyStay() {
  const { customer, locale, w } = useSession();
  const t = orderText(locale);
  const router = useRouter();
  const params = useLocalSearchParams<{ code?: string }>();
  const { data, problem, reload, setData } = useApi<MyStays>(customer ? "/customer/stays" : null, 10_000);
  const [code, setCode] = useState("");
  const [failed, setFailed] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [chosen, setChosen] = useState<string | null>(null);
  useEffect(() => {
    if (params.code) setCode(params.code);
  }, [params.code]);
  const scan = <Button tone="secondary" icon="qr-code-outline" title={w.scan} onPress={() => router.push("/scan")} />;
  if (!customer) {
    return (
      <Screen top>
        <T kind="title">{t.my_stay}</T>
        <SignInNeeded next={code ? `/my-stay?code=${encodeURIComponent(code)}` : "/my-stay"} />
      </Screen>
    );
  }
  const join = async () => {
    setBusy(true);
    setFailed(null);
    try {
      setData(await call<MyStays>("POST", "/customer/stays/join", { code }));
      setCode("");
      router.setParams({ code: undefined });
    } catch (e) {
      setFailed(problemText(e));
    } finally {
      setBusy(false);
    }
  };
  const stays = data?.data ?? [];
  const stay = stays.find((s) => s.id === chosen) ?? stays.find((s) => s.state !== "upcoming") ?? stays[0];
  return (
    <Screen top onRefresh={reload}>
      <T kind="title">{t.my_stay}</T>
      {data ? <Notice text={problem} /> : <Loading problem={problem} retry={reload} />}
      {stays.length > 1 ? <Strip>{stays.map((s) => <Chip key={s.id} title={s.hotel} on={s.id === stay?.id} onPress={() => setChosen(s.id)} />)}</Strip> : null}
      {data && (!stays.length || code) ? (
        <Card>
          {stays.length ? null : <T kind="strong">{t.no_stays}</T>}
          <T kind="muted">{t.no_stays_how}</T>
          <Input label={t.code_from_tablet} value={code} onChangeText={(x) => setCode(x.toUpperCase())} autoCapitalize="characters" autoCorrect={false} maxLength={12} style={{ letterSpacing: 3 }} />
          <Notice text={failed} />
          <Button title={t.join} busy={busy} disabled={code.length < 8} onPress={join} />
        </Card>
      ) : null}
      {stay ? <Stay key={stay.id} stay={stay} onChange={reload} /> : null}
      {scan}
    </Screen>
  );
}
