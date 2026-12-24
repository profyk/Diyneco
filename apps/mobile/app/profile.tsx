import { LOCALE_NAMES, LOCALES } from "@words/i18n";
import { useRouter } from "expo-router";
import { useMemo, useState } from "react";

import { call, problemText, type Schemas } from "@/lib/api";
import { countries, flag } from "@/lib/countries";
import { useSession } from "@/lib/session";
import { Button, Card, Chip, Input, Notice, Screen, SignInNeeded, T, Toggle, Wrap } from "@/ui";

/** The form every new traveller fills in once, and where they change it later. */
export default function Profile() {
  const { customer, locale, setLocale, setCustomer, t, w } = useSession();
  const router = useRouter();
  const [name, setName] = useState(customer?.name ?? "");
  const [phone, setPhone] = useState(customer?.phone ?? "");
  const [country, setCountry] = useState(customer?.country ?? "");
  const [find, setFind] = useState("");
  const [marketing, setMarketing] = useState(customer?.marketing_opt_in ?? false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const all = useMemo(() => countries(locale), [locale]);
  if (!customer) return <Screen><SignInNeeded next="/profile" /></Screen>;
  const wanted = find.trim().toLowerCase();
  const found = wanted ? all.filter((c) => c.name.toLowerCase().includes(wanted) || c.code.toLowerCase() === wanted).slice(0, 8) : [];
  const number = phone.replace(/[\s()-]/g, "");
  const phoneOk = /^\+[1-9]\d{6,14}$/.test(number);
  const save = async () => {
    setBusy(true);
    setProblem(null);
    try {
      const body: Schemas["ProfileIn"] = { name: name.trim(), phone: number, country, language: locale, marketing_opt_in: marketing, marketing_consent_text: marketing ? t.marketing_consent : null };
      setCustomer(await call<Schemas["CustomerOut"]>("PUT", "/customer/me/profile", body));
      if (router.canGoBack()) router.back();
      else router.replace("/");
    } catch (e) {
      setProblem(problemText(e));
    } finally {
      setBusy(false);
    }
  };
  const picked = all.find((c) => c.code === country);
  return (
    <Screen>
      <T kind="title">{w.profile_title}</T>
      <T kind="muted">{w.profile_text}</T>
      <Input label={t.name} value={name} onChangeText={setName} autoComplete="name" textContentType="name" maxLength={120} />
      <Input label={t.phone} value={phone} onChangeText={setPhone} keyboardType="phone-pad" autoComplete="tel" textContentType="telephoneNumber" hint={phone && !phoneOk ? w.phone_bad : w.phone_hint} />
      <Input label={w.country} value={find} onChangeText={setFind} placeholder={picked ? `${flag(picked.code)} ${picked.name}` : w.choose_country} autoCorrect={false} />
      {found.length ? <Wrap>{found.map((c) => <Chip key={c.code} title={`${flag(c.code)} ${c.name}`} on={c.code === country} onPress={() => { setCountry(c.code); setFind(""); }} />)}</Wrap> : null}
      <T kind="strong">{t.language}</T>
      <Wrap>{LOCALES.map((l) => <Chip key={l} title={LOCALE_NAMES[l]} on={l === locale} onPress={() => setLocale(l)} />)}</Wrap>
      <Card><Toggle label={t.marketing_consent} value={marketing} onChange={setMarketing} /></Card>
      <T kind="small">{t.privacy_note}</T>
      <Notice text={problem} />
      <Button title={w.save} busy={busy} disabled={!name.trim() || !phoneOk || !country} onPress={save} />
    </Screen>
  );
}
