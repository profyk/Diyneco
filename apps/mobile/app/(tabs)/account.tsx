import { LOCALE_NAMES, LOCALES } from "@words/i18n";
import { useRouter } from "expo-router";
import { useState } from "react";
import { Alert, Linking } from "react-native";

import { PropertyCard } from "@/features/property-card";
import { call, newKey, problemText, type Schemas } from "@/lib/api";
import { SITE_URL } from "@/lib/config";
import { showDay } from "@/lib/dates";
import { formatMoney } from "@/lib/money";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { Button, Card, Chip, Loading, Notice, Row, Screen, SignInNeeded, T, Toggle, Wrap } from "@/ui";
import { PushCard } from "./alerts";

type Booking = Schemas["TravellerBooking"];
type Table = Schemas["TravellerReservation"];

export default function Account() {
  const { customer, t, w, locale, setLocale } = useSession();
  const router = useRouter();
  return (
    <Screen top>
      <T kind="title">{customer?.name || t.account}</T>
      {customer ? <Mine customer={customer} /> : <SignInNeeded next="/account" />}
      <T kind="heading">{t.language}</T>
      <Wrap>{LOCALES.map((l) => <Chip key={l} title={LOCALE_NAMES[l]} on={l === locale} onPress={() => { setLocale(l); if (customer) void call("PATCH", "/customer/me", { language: l }).catch(() => undefined); }} />)}</Wrap>
      <Button tone="secondary" icon="chatbubbles-outline" title={w.support} onPress={() => router.push("/help")} />
      <Button tone="plain" title={w.privacy_link} onPress={() => void Linking.openURL(`${SITE_URL}/privacy`)} />
      <Button tone="plain" title={t.terms} onPress={() => void Linking.openURL(`${SITE_URL}/terms`)} />
    </Screen>
  );
}

function Mine({ customer }: { customer: Schemas["CustomerOut"] }) {
  const { t, w, signOut, setCustomer } = useSession();
  const router = useRouter();
  const bookings = useApi<Schemas["TravellerBookingList"]>("/customer/bookings");
  const tables = useApi<Schemas["TravellerReservationList"]>("/customer/reservations");
  const saved = useApi<Schemas["FavouriteList"]>("/customer/favourites");
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const run = async (work: () => Promise<unknown>) => {
    setBusy(true);
    setProblem(null);
    try {
      await work();
    } catch (e) {
      setProblem(problemText(e));
    } finally {
      setBusy(false);
    }
  };
  const change = (body: Schemas["CustomerPatch"]) => run(async () => setCustomer(await call<Schemas["CustomerOut"]>("PATCH", "/customer/me", body)));
  const sure = (title: string, text: string, work: () => Promise<unknown>) =>
    Alert.alert(title, text, [{ text: w.leave, style: "cancel" }, { text: title, style: "destructive", onPress: () => void run(work) }]);
  return (
    <>
      <T kind="muted">{customer.email}</T>
      <Button tone="secondary" icon="create-outline" title={t.guest_details} onPress={() => router.push("/profile")} />
      <Notice text={problem} />
      <T kind="heading">{t.my_bookings}</T>
      {!bookings.data ? <Loading problem={bookings.problem} retry={bookings.reload} /> : bookings.data.data.map((b) => (
        <BookingCard key={b.reference} b={b} busy={busy} onCancel={() => sure(t.cancel_booking, b.cancellation_fee?.amount_minor ? `${t.cancel_fee}: ${formatMoney(b.cancellation_fee)}` : (b.policy ?? ""), async () => { await call("POST", `/customer/bookings/${b.reference}/cancel`, undefined, { key: newKey() }); await bookings.reload(); })} />
      ))}
      <T kind="heading">{t.my_tables}</T>
      {tables.data?.data.map((r) => <TableCard key={r.reference} r={r} busy={busy} onCancel={() => sure(t.cancel_table, `${r.outlet.name} · ${r.local_date}`, async () => { await call("POST", `/customer/reservations/${r.reference}/cancel`, undefined, { key: newKey() }); await tables.reload(); })} />)}
      {saved.data?.data.length ? <T kind="heading">{t.favourites}</T> : null}
      {saved.data?.data.map((p) => <PropertyCard key={p.id} p={p} />)}
      <T kind="heading">{w.alerts}</T>
      <PushCard />
      <Card>
        <Toggle label={w.notify} value={customer.notify_push} disabled={busy} onChange={(v) => void change({ notify_push: v })} />
        <Toggle label={w.remind} value={customer.notify_reminders} disabled={busy} onChange={(v) => void change({ notify_reminders: v })} />
        <Toggle label={t.marketing_consent} value={customer.marketing_opt_in} disabled={busy} onChange={(v) => void change({ marketing_opt_in: v, marketing_consent_text: v ? t.marketing_consent : null })} />
      </Card>
      <Button tone="secondary" icon="log-out-outline" title={t.sign_out} onPress={() => void signOut()} />
      <Button tone="danger" title={t.delete_account} onPress={() => sure(t.delete_account, w.delete_sure, async () => { await call("DELETE", "/customer/me"); await signOut(); })} />
    </>
  );
}

function BookingCard({ b, busy, onCancel }: { b: Booking; busy: boolean; onCancel: () => void }) {
  const { t, locale } = useSession();
  const router = useRouter();
  const open = b.status === "confirmed" || b.status === "held";
  return (
    <Card>
      <T kind="strong">{b.property?.name}</T>
      <T kind="muted">{showDay(b.arrival_date, locale)} – {showDay(b.departure_date, locale)} · {b.room_type}</T>
      <Row label={`${b.reference} · ${b.status.replace(/_/g, " ")}`} value={formatMoney(b.total, locale)} />
      {b.status === "held" && b.payment_mode === "online" ? <Button title={t.confirm_booking} onPress={() => router.push({ pathname: "/pay", params: { booking: b.reference } })} /> : null}
      {open ? <Button tone="plain" title={t.cancel_booking} disabled={busy} onPress={onCancel} /> : null}
    </Card>
  );
}

function TableCard({ r, busy, onCancel }: { r: Table; busy: boolean; onCancel: () => void }) {
  const { t } = useSession();
  const router = useRouter();
  const { table_token: token } = r;
  return (
    <Card>
      <T kind="strong">{r.outlet.name}{r.property?.name ? `, ${r.property.name}` : ""}</T>
      <T kind="muted">{r.local_date} {r.local_time.slice(0, 5)} · {r.party_size} {t.guests.toLowerCase()} · {r.status.replace(/_/g, " ")}</T>
      {token ? <Button title={t.table} onPress={() => router.push({ pathname: "/table", params: { token } })} /> : null}
      {r.status === "confirmed" || r.status === "pending_approval" ? <Button tone="plain" title={t.cancel_table} disabled={busy} onPress={onCancel} /> : null}
    </Card>
  );
}
