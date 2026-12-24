import { payText } from "@words/pay/text";
import { useLocalSearchParams, useRouter } from "expo-router";
import * as WebBrowser from "expo-web-browser";
import { useCallback, useEffect, useRef, useState } from "react";

import { call, problemText, type Schemas } from "@/lib/api";
import { formatMoney } from "@/lib/money";
import { useSession } from "@/lib/session";
import { Button, Card, Loading, Notice, Screen, T } from "@/ui";

type Payment = Schemas["GuestPaymentOut"];
type Booking = Schemas["TravellerBooking"];

/** Opens the provider's page in the phone's own browser and asks the server what happened. Only
 * the server's answer counts: coming back to the app proves nothing. */
export default function Pay() {
  const { locale, w, t: words } = useSession();
  const t = payText(locale);
  const router = useRouter();
  const p = useLocalSearchParams<{ payment?: string; booking?: string; url?: string; back?: string }>();
  const [payment, setPayment] = useState<Payment | null>(null);
  const [booking, setBooking] = useState<Booking | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const opened = useRef(false);
  const waiting = p.booking ? !booking || (booking.status === "held" && booking.payment_result !== "failed") : !payment || payment.status === "pending";
  const test = Boolean(payment?.test_mode ?? booking?.test_mode);

  const ask = useCallback(async () => {
    try {
      if (p.booking) setBooking(await call<Booking>("POST", `/customer/bookings/${encodeURIComponent(p.booking)}/payment-check`));
      else if (p.payment) setPayment(await call<Payment>("GET", `/customer/payments/${p.payment}`));
      setProblem(null);
    } catch (e) {
      setProblem(problemText(e));
    }
  }, [p.booking, p.payment]);
  useEffect(() => {
    void ask();
  }, [ask]);
  useEffect(() => {
    if (!waiting) {
      if (opened.current) void Promise.resolve(WebBrowser.dismissBrowser()).catch(() => undefined);
      return;
    }
    const timer = setInterval(() => void ask(), 4_000);
    return () => clearInterval(timer);
  }, [waiting, ask]);

  const url = payment?.checkout_url ?? booking?.checkout_url ?? p.url;
  const open = async () => {
    if (!url?.startsWith("https://")) return;
    opened.current = true;
    await WebBrowser.openBrowserAsync(url);
    await ask();
  };
  const finish = async (outcome: "succeeded" | "failed") => {
    setBusy(true);
    try {
      await call("POST", p.booking ? `/customer/bookings/${p.booking}/sandbox` : `/customer/payments/${p.payment}/test-outcome`, { outcome });
      await ask();
    } catch (e) {
      setProblem(problemText(e));
    } finally {
      setBusy(false);
    }
  };
  const loaded = payment ?? booking;
  const paid = payment?.status === "succeeded" || booking?.status === "confirmed";
  const closed = payment?.status === "cancelled";
  const text = booking
    ? paid ? t.booking_done : booking.payment_result === "late_refunded" ? t.booking_late : t.booking_failed
    : paid
      ? payment?.applied.amount_minor ? t.paid_text.replace("{a}", formatMoney(payment.applied, locale)).replace("{h}", payment.property) : t.returned.replace("{a}", formatMoney(payment?.refunded, locale))
      : closed ? t.closed_text : t.not_paid_text;
  return (
    <Screen>
      {!loaded ? <Loading problem={problem} retry={ask} /> : null}
      {loaded && waiting ? (
        <Card>
          <T kind="heading">{test ? t.test_title : t.title}</T>
          <T kind="title">{formatMoney(loaded.total, locale)}</T>
          {test ? (
            <>
              <Notice tone="warn" text={t.test} />
              <Button title={t.test_ok} busy={busy} onPress={() => finish("succeeded")} />
              <Button tone="secondary" title={t.test_fail} disabled={busy} onPress={() => finish("failed")} />
            </>
          ) : (
            <>
              <T kind="muted">{w.pay_wait}</T>
              <Button icon="lock-closed-outline" title={w.pay_open} onPress={open} />
              <T kind="small">{t.checking_text}</T>
            </>
          )}
          <Notice text={problem} />
        </Card>
      ) : null}
      {loaded && !waiting ? (
        <Card>
          <T kind="heading">{paid ? t.paid : closed ? t.closed : t.not_paid}</T>
          <Notice tone={paid ? "good" : "warn"} text={text} />
          {test ? <T kind="small">{t.test}</T> : null}
        </Card>
      ) : null}
      <Button tone={waiting ? "plain" : "primary"} title={p.booking ? words.my_bookings : t.back} onPress={() => (p.booking ? router.dismissTo("/account") : router.canGoBack() ? router.back() : router.replace((p.back ?? "/my-stay") as "/my-stay"))} />
    </Screen>
  );
}
