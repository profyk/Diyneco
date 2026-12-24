/** Tips of the guest's choice, and paying on the provider's own page. There is no card field here
 * and there never may be (D121). */
import { orderText } from "@words/ordering/text";
import { payText } from "@words/pay/text";
import { useRouter } from "expo-router";
import { useRef, useState } from "react";

import { call, newKey, problemText, type Schemas } from "@/lib/api";
import { decimals, formatMoney, type Money, parseTyped, share } from "@/lib/money";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { Button, Card, Chip, Input, Notice, Row, T, Wrap } from "@/ui";

type Options = Schemas["PayOptions"];
export const usePayOptions = (base: string | null) => useApi<Options>(base ? `${base}/pay` : null, 10_000).data;

/** Suggestions are worked out from `base`; nothing is chosen for the guest. */
export function TipChoice({ base, offered, suggested, text, onChoose }: { base: Money; offered: Money | null; suggested: number[]; text: string; onChoose: (tip: Money | null) => Promise<void> }) {
  const { locale } = useSession();
  const t = orderText(locale);
  const [own, setOwn] = useState("");
  const [busy, setBusy] = useState(false);
  const scale = 10 ** decimals(base.currency);
  const options = [...new Set(suggested.map((bp) => Math.round((base.amount_minor * bp) / 10000 / scale) * scale))].filter((x) => x > 0);
  const typed = parseTyped(own, base.currency);
  const choose = async (minor: number | null) => {
    setBusy(true);
    await onChoose(minor === null ? null : { amount_minor: minor, currency: base.currency }).finally(() => setBusy(false));
    setOwn("");
  };
  return (
    <Card>
      <T kind="heading">{t.tip_title}</T>
      <T kind="muted">{text}</T>
      {offered ? <Notice tone="good" text={t.tip_saved.replace("{a}", formatMoney(offered, locale))} /> : null}
      <Wrap>
        {options.map((x) => <Chip key={x} on={offered?.amount_minor === x} disabled={busy} title={formatMoney({ amount_minor: x, currency: base.currency }, locale)} onPress={() => void choose(x)} />)}
        {offered ? <Chip title={t.no_tip} disabled={busy} onPress={() => void choose(null)} /> : null}
      </Wrap>
      <Input label={`${t.other_amount} (${base.currency})`} keyboardType="decimal-pad" value={own} onChangeText={setOwn} />
      {typed ? <Button tone="secondary" title="OK" busy={busy} onPress={() => void choose(typed)} /> : null}
    </Card>
  );
}

export function PayPanel({ base, options, tip, back }: { base: string; options: Options; tip: Money | null; back: string }) {
  const { locale } = useSession();
  const t = payText(locale);
  const router = useRouter();
  const { due } = options;
  const [own, setOwn] = useState<string | null>(null); // null: the whole bill
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const attempt = useRef<{ body: string; key: string } | null>(null);
  const digits = decimals(due.currency);
  const money = (minor: number) => formatMoney({ amount_minor: minor, currency: due.currency }, locale);
  if (due.amount_minor <= 0) return <Notice tone="good" text={t.nothing_due} />;
  const minor = own === null ? due.amount_minor : (parseTyped(own, due.currency) ?? 0);
  const valid = minor > 0 && minor <= due.amount_minor;
  const total = minor + (tip?.amount_minor ?? 0);
  const pay = async () => {
    setBusy(true);
    setProblem(null);
    const body = { amount: { amount_minor: minor, currency: due.currency }, tip };
    // The same request again (a double tap, a lost answer) keeps its key and opens one checkout.
    const text = JSON.stringify(body);
    if (attempt.current?.body !== text) attempt.current = { body: text, key: newKey() };
    try {
      const p = await call<Schemas["GuestPaymentOut"]>("POST", `${base}/pay`, body, { key: attempt.current.key });
      router.push({ pathname: "/pay", params: { payment: p.id, url: p.checkout_url ?? "", back } });
    } catch (e) {
      attempt.current = null;
      setProblem(problemText(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Card>
      <T kind="heading">{t.title}</T>
      {options.test_mode ? <Notice tone="warn" text={t.test} /> : null}
      {options.wait ? (
        <Notice tone="warn" text={options.wait} />
      ) : (
        <>
          <Wrap>
            <Chip title={t.all} on={own === null} onPress={() => setOwn(null)} />
            {[2, 3, 4].map((n) => <Chip key={n} title={t.split.replace("{n}", String(n))} onPress={() => setOwn((share(due.amount_minor, n) / 10 ** digits).toFixed(digits))} />)}
            <Chip title={t.part} on={own !== null} onPress={() => setOwn(own ?? "")} />
          </Wrap>
          {own !== null ? <Input label={`${t.amount} (${due.currency})`} keyboardType="decimal-pad" value={own} onChangeText={setOwn} hint={own && !valid ? t.too_much.replace("{a}", formatMoney(due, locale)) : undefined} /> : null}
          {valid && tip?.amount_minor ? <Row label={t.tip_line} value={formatMoney(tip, locale)} /> : null}
          {valid ? <Row strong label={t.you_pay} value={money(total)} /> : null}
          <Button icon="lock-closed-outline" title={t.pay.replace("{a}", valid ? money(total) : "")} busy={busy} disabled={!valid} onPress={pay} />
          <T kind="small">{t.secure.replace("{p}", options.provider ?? "")}</T>
          <T kind="small">{t.methods}: {options.methods.join(", ")}</T>
        </>
      )}
      <Notice text={problem} />
    </Card>
  );
}
