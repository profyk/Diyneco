"use client";

import type { components } from "@diyneco/api-client";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { formatMoney, type Money } from "../api";
import { call, problemText } from "../client";
import { codeFromAddress } from "../ordering/fragment";
import { type Menu, MenuView } from "../ordering/Menu";
import { card, primary, Problem, Row, secondary, ServiceNote, TipChoice } from "../ordering/parts";
import { orderText } from "../ordering/text";
import { PayPanel, usePayOptions } from "../pay/PayPanel";
import { payText } from "../pay/text";
import { usePolling } from "../ordering/usePolling";
import { useSession } from "../Session";

type View = components["schemas"]["TableView"];

/** Ordering from a restaurant table (D120). The QR code's token stays after the #, so it never
 * reaches a server log or another site. */
export function TableOrder() {
  const { customer, ready, locale, t: words } = useSession();
  const t = orderText(locale);
  const router = useRouter();
  const [token, setToken] = useState<string | null | undefined>(undefined);
  useEffect(() => {
    const read = () => setToken(codeFromAddress("t"));
    read();
    window.addEventListener("hashchange", read);
    return () => window.removeEventListener("hashchange", read);
  }, []);
  useEffect(() => {
    if (ready && !customer && token) router.replace("/account/sign-in?next=/table");
  }, [ready, customer, token, router]);
  const base = customer && token ? `/customer/tables/${encodeURIComponent(token)}` : null;
  const view = usePolling<View>(base, 8_000);
  const menu = usePolling<Menu>(base ? `${base}/menu` : null, 60_000);
  const [tab, setTab] = useState<"menu" | "bill">("menu");
  const pay = usePayOptions(base && view.data?.bill ? base : null).data;
  const [tip, setTip] = useState<Money | null>(null); // sent when they ask for the bill
  const [problem, setProblem] = useState<string | null>(null);
  if (token === null) return <p className="mx-auto max-w-md p-10 text-center text-muted">{t.table_help}</p>;
  if (!view.data) return <div className="mx-auto max-w-md p-10 text-center">{view.problem ? <Problem text={view.problem} /> : "…"}</div>;
  const v = view.data;
  const bill = v.bill;
  const ask = async (tip: Money | null) => {
    setProblem(null);
    try {
      view.setData(await call<View>("POST", `${base}/ask-bill`, { tip }));
    } catch (e) {
      setProblem(problemText(e));
    }
  };
  const status: Record<string, string> = { new: t.waiting_waiter, sent: t.sent_kitchen, preparing: t.preparing, ready: t.ready, served: t.served };
  return (
    <div className="mx-auto grid max-w-3xl gap-5 px-4 py-8">
      <header>
        <h1 className="font-display text-2xl font-semibold">{v.outlet}</h1>
        <p className="text-muted">{v.property} · {words.table} {v.table}</p>
      </header>
      {v.ordering === "ask_waiter" ? <p role="status" className="rounded-lg bg-warn-bg px-4 py-3 text-warn">{t.ask_waiter}</p> : null}
      <nav aria-label={t.order_here} className="flex gap-1 rounded-full bg-surface-2 p-1">
        {(["menu", "bill"] as const).map((x) => (
          <button key={x} type="button" aria-current={tab === x ? "page" : undefined} onClick={() => setTab(x)} className={`min-h-11 flex-1 rounded-full px-4 font-medium ${tab === x ? "bg-blue text-white" : "text-ink"}`}>
            {t[x]}
            {x === "bill" && bill ? ` · ${formatMoney(bill.due, locale)}` : ""}
          </button>
        ))}
      </nav>
      <Problem text={problem ?? view.problem} />
      {tab === "menu" && menu.data ? (
        <MenuView
          menu={menu.data}
          locale={locale}
          ordering={v.ordering === "open" && base ? { path: `${base}/orders`, quote: `${base}/quote`, kind: "table", confirmed: v.confirmed_by_waiter, onPlaced: () => { setTab("bill"); void view.reload(); } } : undefined}
        />
      ) : null}
      {tab === "bill" && !bill ? (
        <>
          <ServiceNote rule={v.service} t={t} />
          <p className="text-muted">{t.bill_private}</p>
        </>
      ) : null}
      {tab === "bill" && bill ? (
        <>
          <section className={card}>
            <p className="text-sm text-muted">{t.served_by} {bill.server} · #{bill.number}</p>
            <ul className="mt-2 divide-y divide-line">
              {bill.items.map((i) => (
                <li key={i.id} className="flex justify-between gap-3 py-3">
                  <span>{i.quantity}× {i.name}<span className="block text-sm text-muted">{status[i.status] ?? i.status}</span></span>
                  <span className="tabular-nums">{formatMoney(i.line_total, locale)}</span>
                </li>
              ))}
            </ul>
            <dl className="mt-3 grid gap-2">
              {bill.service.amount_minor ? <Row label={`${t.service} (${bill.service_bp / 100}%)`} value={formatMoney(bill.service, locale)} /> : null}
              {bill.paid.amount_minor ? <Row label={t.paid} value={formatMoney(bill.paid, locale)} /> : null}
              <Row label={t.balance} value={formatMoney(bill.due, locale)} strong />
            </dl>
          </section>
          <TipChoice base={bill.due} offered={bill.bill_requested_at ? bill.tip_offer : tip} suggested={bill.service_bp ? [] : v.service.suggested_bp} text={pay?.available ? payText(locale).tip_with : bill.service_bp ? t.tip_text_table : t.tip_text_table_none} t={t} locale={locale} onChoose={async (x) => (bill.bill_requested_at ? ask(x) : setTip(x))} />
          {pay?.available && base ? <PayPanel base={base} options={pay} tip={bill.bill_requested_at ? bill.tip_offer : tip} back="/table" locale={locale} /> : null}
          {bill.bill_requested_at ? (
            <p role="status" className="rounded-lg bg-good-bg px-4 py-3 text-good">{t.bill_asked}</p>
          ) : (
            <button type="button" className={pay?.available ? secondary : primary} onClick={() => ask(tip)}>{t.ask_bill}</button>
          )}
        </>
      ) : null}
    </div>
  );
}
