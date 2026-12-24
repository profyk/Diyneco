import { orderText } from "@words/ordering/text";
import { payText } from "@words/pay/text";
import { useLocalSearchParams, useRouter } from "expo-router";
import { useState } from "react";

import { PayPanel, TipChoice, usePayOptions } from "@/features/bill";
import { MenuView } from "@/features/menu";
import { call, problemText, type Schemas } from "@/lib/api";
import { formatMoney, type Money } from "@/lib/money";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { Button, Card, Chip, Loading, Notice, Row, Screen, SignInNeeded, Strip, T } from "@/ui";

type View = Schemas["TableView"];

/** Ordering and paying at a restaurant table, after scanning its QR code (D120). */
export default function Table() {
  const { customer, locale, t: words } = useSession();
  const t = orderText(locale);
  const router = useRouter();
  const { token } = useLocalSearchParams<{ token?: string }>();
  const base = customer && token ? `/customer/tables/${encodeURIComponent(token)}` : null;
  const view = useApi<View>(base, 8_000);
  const menu = useApi<Schemas["GuestMenu"]>(base ? `${base}/menu` : null, 60_000);
  const pay = usePayOptions(base && view.data?.bill ? base : null);
  const [tab, setTab] = useState<"menu" | "bill">("menu");
  const [tip, setTip] = useState<Money | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  if (!token) return <Screen><T>{t.table_help}</T><Button icon="qr-code-outline" title={words.table} onPress={() => router.replace("/scan")} /></Screen>;
  if (!customer) return <Screen><SignInNeeded next={`/table?token=${encodeURIComponent(token)}`} /></Screen>;
  const v = view.data;
  if (!v) return <Screen><Loading problem={view.problem} retry={view.reload} /></Screen>;
  const { bill } = v;
  const ask = async (wanted: Money | null) => {
    setProblem(null);
    try {
      view.setData(await call<View>("POST", `${base}/ask-bill`, { tip: wanted }));
    } catch (e) {
      setProblem(problemText(e));
    }
  };
  const status: Record<string, string> = { new: t.waiting_waiter, sent: t.sent_kitchen, preparing: t.preparing, ready: t.ready, served: t.served };
  const chosenTip = bill?.bill_requested_at ? bill.tip_offer : tip;
  return (
    <Screen onRefresh={view.reload}>
      <T kind="title">{v.outlet}</T>
      <T kind="muted">{v.property} · {words.table} {v.table}</T>
      {v.ordering === "ask_waiter" ? <Notice tone="warn" text={t.ask_waiter} /> : null}
      <Notice text={problem ?? view.problem} />
      <Strip>
        <Chip title={t.menu} on={tab === "menu"} onPress={() => setTab("menu")} />
        <Chip title={t.bill} on={tab === "bill"} onPress={() => setTab("bill")} />
      </Strip>
      {tab === "menu" ? (
        menu.data ? (
          <MenuView menu={menu.data} ordering={v.ordering === "open" ? { path: `${base}/orders`, quote: `${base}/quote`, kind: "table", confirmed: v.confirmed_by_waiter, onPlaced: () => { setTab("bill"); void view.reload(); } } : undefined} />
        ) : (
          <Loading problem={menu.problem} retry={menu.reload} />
        )
      ) : !bill ? (
        <T kind="muted">{t.bill_private}</T>
      ) : (
        <>
          <Card>
            <T kind="muted">{t.served_by} {bill.server} · #{bill.number}</T>
            {bill.items.map((i) => <Row key={i.id} label={`${i.quantity}× ${i.name}\n${status[i.status] ?? i.status}`} value={formatMoney(i.line_total, locale)} />)}
            {bill.service.amount_minor ? <Row label={`${t.service} (${bill.service_bp / 100}%)`} value={formatMoney(bill.service, locale)} /> : null}
            {bill.paid.amount_minor ? <Row label={t.paid} value={formatMoney(bill.paid, locale)} /> : null}
            <Row strong label={t.balance} value={formatMoney(bill.due, locale)} />
          </Card>
          {v.service.mode !== "off" ? (
            <TipChoice base={bill.due} offered={chosenTip} suggested={bill.service_bp ? [] : v.service.suggested_bp} text={pay?.available ? payText(locale).tip_with : bill.service_bp ? t.tip_text_table : t.tip_text_table_none} onChoose={async (x) => (bill.bill_requested_at ? ask(x) : setTip(x))} />
          ) : null}
          {pay?.available && base ? <PayPanel base={base} options={pay} tip={chosenTip} back={`/table?token=${encodeURIComponent(token)}`} /> : null}
          {bill.bill_requested_at ? <Notice tone="good" text={t.bill_asked} /> : <Button tone={pay?.available ? "secondary" : "primary"} title={t.ask_bill} onPress={() => void ask(tip)} />}
        </>
      )}
    </Screen>
  );
}
