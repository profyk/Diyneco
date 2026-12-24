import { payText } from "@words/pay/text";
import { useLocalSearchParams, useRouter } from "expo-router";
import { useRef, useState } from "react";

import { ApiProblem, call, newKey, problemText, query, type Schemas } from "@/lib/api";
import { showDay } from "@/lib/dates";
import { formatMoney } from "@/lib/money";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { Button, Card, Chip, Input, Loading, Notice, Row, Screen, SignInNeeded, T, Toggle, Wrap } from "@/ui";
import type { StayQuote } from "./property/[slug]";

export default function Book() {
  const { customer, t, locale } = useSession();
  const router = useRouter();
  const q = useLocalSearchParams<{ slug: string; room: string; arrival: string; departure: string; adults: string; children: string }>();
  const pt = payText(locale);
  const base = `/marketplace/properties/${encodeURIComponent(q.slug)}`;
  const { data: p, problem, reload } = useApi<Schemas["PropertyPage"]>(query(base, { arrival: q.arrival, departure: q.departure, adults: q.adults, children: q.children }));
  const online = useApi<Schemas["BookingPayOptions"]>(`${base}/payment-options`).data;
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [requests, setRequests] = useState("");
  const [accepted, setAccepted] = useState(false);
  const [payment, setPayment] = useState<"at_property" | "online">("at_property");
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  const [done, setDone] = useState<Schemas["TravellerBooking"] | null>(null);
  const attempt = useRef<{ body: string; key: string } | null>(null);
  if (!customer) return <Screen><SignInNeeded next={query("/book", q)} /></Screen>;
  if (done) {
    return (
      <Screen>
        <Card>
          <T kind="title">✓ {t.booked_title}</T>
          <T selectable kind="strong">{t.reference}: {done.reference}</T>
          <T kind="muted">{p?.name} · {showDay(done.arrival_date, locale)} – {showDay(done.departure_date, locale)}</T>
          <T>{t.pay_at_property}</T>
          <Button title={t.my_bookings} onPress={() => router.dismissTo("/account")} />
        </Card>
      </Screen>
    );
  }
  if (!p) return <Screen><Loading problem={problem} retry={reload} /></Screen>;
  const room = p.room_types.find((r) => r.id === q.room);
  const quote = room?.quote as StayQuote | null | undefined;
  if (!room || !quote?.bookable) return <Screen><Notice tone="warn" text={quote?.problems[0]?.message ?? t.sold_out} /><Button title={t.choose_dates} onPress={() => router.back()} /></Screen>;
  const book = async () => {
    setBusy(true);
    setFailed(null);
    const body: Schemas["MarketplaceBookingIn"] = {
      slug: p.slug, room_type_id: room.id, arrival: q.arrival, departure: q.departure, adults: Number(q.adults), children: Number(q.children),
      guest_name: name.trim() || null, guest_phone: phone.replace(/[\s()-]/g, "") || null, special_requests: requests.trim() || null,
      expected_total_minor: quote.total.amount_minor, accept_policy: accepted, payment,
    };
    const text = JSON.stringify(body);
    if (attempt.current?.body !== text) attempt.current = { body: text, key: newKey() };
    try {
      const made = await call<Schemas["TravellerBooking"]>("POST", "/customer/bookings", body, { key: attempt.current.key });
      if (made.checkout_url) router.replace({ pathname: "/pay", params: { booking: made.reference, url: made.checkout_url } });
      else setDone(made);
    } catch (e) {
      attempt.current = null;
      if (e instanceof ApiProblem && e.code === "PRICE_CHANGED") await reload(); // shows the new price to accept
      setFailed(problemText(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Screen footer={<Button title={`${t.confirm_booking} · ${formatMoney(quote.total, locale)}`} busy={busy} disabled={!accepted} onPress={book} />}>
      <Card>
        <T kind="heading">{p.name}</T>
        <T kind="muted">{room.name}</T>
        <T>{showDay(q.arrival, locale)} – {showDay(q.departure, locale)} · {q.adults} {t.adults.toLowerCase()}{q.children !== "0" ? `, ${q.children} ${t.children.toLowerCase()}` : ""}</T>
        {quote.nights.map((n) => <Row key={n.date} label={showDay(n.date, locale)} value={formatMoney(n.total, locale)} />)}
        {quote.charges.map((c) => <Row key={c.name} label={c.name} value={formatMoney(c.amount, locale)} />)}
        <Row strong label={t.total_stay} value={formatMoney(quote.total, locale)} />
      </Card>
      <T kind="heading">{t.guest_details}</T>
      <Input label={t.name} placeholder={customer.name} value={name} onChangeText={setName} maxLength={120} />
      <Input label={t.phone} placeholder={customer.phone ?? "+27…"} value={phone} onChangeText={setPhone} keyboardType="phone-pad" />
      <Input label={t.special_requests} value={requests} onChangeText={setRequests} maxLength={1000} multiline />
      <Card>
        <T kind="strong">{t.cancellation}</T>
        <T>{p.policy}</T>
        {p.house_rules ? <><T kind="strong">{t.house_rules}</T><T>{p.house_rules}</T></> : null}
        <Toggle label={t.accept_policy} value={accepted} onChange={setAccepted} />
      </Card>
      {online?.available ? (
        <Card>
          <Wrap>
            <Chip title={t.pay_at_property} on={payment === "at_property"} onPress={() => setPayment("at_property")} />
            <Chip title={pt.online_now.replace("{p}", online.provider ?? "")} on={payment === "online"} onPress={() => setPayment("online")} />
          </Wrap>
          {online.test_mode ? <Notice tone="warn" text={pt.test} /> : <T kind="small">{pt.secure.replace("{p}", online.provider ?? "")}</T>}
        </Card>
      ) : <T kind="muted">{t.pay_at_property}</T>}
      <Notice text={failed} />
    </Screen>
  );
}
