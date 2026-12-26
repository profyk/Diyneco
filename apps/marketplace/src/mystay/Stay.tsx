"use client";

import type { components } from "@diyneco/api-client";
import { useState } from "react";

import { formatMoney, type Money } from "../api";
import { call, problemText } from "../client";
import { type Menu, MenuView } from "../ordering/Menu";
import { card, primary, Problem, Row, secondary, TipChoice } from "../ordering/parts";
import { orderText } from "../ordering/text";
import { PayPanel, usePayOptions } from "../pay/PayPanel";
import { payText } from "../pay/text";
import { usePolling } from "../ordering/usePolling";
import { useSession } from "../Session";
import { Requests } from "./Requests";

type Summary = components["schemas"]["MyStay"];
type Orders = components["schemas"]["OrderList"];
type Folio = components["schemas"]["GuestFolio"];
type Info = components["schemas"]["GuestInfo"];
type Tab = "menu" | "orders" | "requests" | "bill" | "info";

const STEP: Record<string, Record<string, string>> = {
  en: { PENDING_APPROVAL: "Waiting for the hotel", NEW: "Received", ACCEPTED: "Accepted", PREPARING: "Being prepared", READY: "Ready", ASSIGNED: "Ready", PICKED_UP: "On its way", DELIVERED: "Delivered", CLOSED: "Delivered", DECLINED: "Not accepted", CANCELLED: "Cancelled" },
  pt: { PENDING_APPROVAL: "À espera do hotel", NEW: "Recebido", ACCEPTED: "Aceite", PREPARING: "Em preparação", READY: "Pronto", ASSIGNED: "Pronto", PICKED_UP: "A caminho", DELIVERED: "Entregue", CLOSED: "Entregue", DECLINED: "Não aceite", CANCELLED: "Cancelado" },
  fr: { PENDING_APPROVAL: "En attente de l'hôtel", NEW: "Reçue", ACCEPTED: "Acceptée", PREPARING: "En préparation", READY: "Prête", ASSIGNED: "Prête", PICKED_UP: "En route", DELIVERED: "Livrée", CLOSED: "Livrée", DECLINED: "Refusée", CANCELLED: "Annulée" },
};

/** One stay: what the room tablet shows, on the guest's own phone. */
export function Stay({ stay, onChange }: { stay: Summary; onChange: () => Promise<void> }) {
  const { locale } = useSession();
  const t = orderText(locale);
  const base = `/customer/stays/${stay.id}`;
  const here = stay.state !== "upcoming";
  const [tab, setTab] = useState<Tab>("menu");
  const [placed, setPlaced] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const act = async (path: string, body?: unknown) => {
    setBusy(true);
    setProblem(null);
    try {
      await call("POST", `${base}/${path}`, body);
      await onChange();
    } catch (e) {
      setProblem(problemText(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="grid gap-5">
      <section className={card}>
        <h2 className="font-display text-xl font-semibold">{stay.hotel}</h2>
        <p className="text-muted">
          {stay.room ? `${t.room} ${stay.room} · ` : ""}
          {stay.arrival_date} – {stay.departure_date} · {t.checkout_by} {stay.checkout_time.slice(0, 5)}
        </p>
        {!here ? (
          <div className="mt-4 grid gap-3">
            {stay.check_in_requested_at ? (
              <>
                <p role="status" className="rounded-lg bg-good-bg px-4 py-3 text-good">{t.check_in_asked}</p>
                <button type="button" disabled={busy} className={secondary} onClick={() => act("check-in", { wanted: false })}>{t.take_back}</button>
              </>
            ) : stay.can_check_in ? (
              <button type="button" disabled={busy} className={primary} onClick={() => act("check-in", { wanted: true })}>{t.im_here}</button>
            ) : null}
            <p className="text-sm text-muted">{t.upcoming}</p>
          </div>
        ) : (
          <p className="mt-2 text-sm text-muted">{t.same_bill}</p>
        )}
        <div className="mt-3"><Problem text={problem} /></div>
      </section>
      {here ? (
        <>
          <nav aria-label={t.my_stay} className="flex gap-1 overflow-x-auto rounded-full bg-surface-2 p-1">
            {(["menu", "orders", "requests", "bill", "info"] as const).map((x) => (
              <button key={x} type="button" aria-current={tab === x ? "page" : undefined} onClick={() => { setTab(x); setPlaced(false); }} className={`min-h-11 flex-1 rounded-full px-4 font-medium ${tab === x ? "bg-blue text-white" : "text-ink"}`}>
                {t[x]}
              </button>
            ))}
          </nav>
          {tab === "menu" ? <StayMenu base={base} enabled={stay.ordering_enabled} onPlaced={() => { setPlaced(true); setTab("orders"); }} /> : null}
          {tab === "orders" ? <OrdersTab base={base} placed={placed} /> : null}
          {tab === "requests" ? <Requests base={base} /> : null}
          {tab === "bill" ? (
            <Bill
              base={base}
              stay={stay}
              busy={busy}
              onTip={(tip) => act("tip", { tip })}
              onLeave={(wanted) => act("check-out", { wanted })}
            />
          ) : null}
          {tab === "info" ? <InfoTab base={base} onRemove={stay.booked_by_me ? undefined : () => act("leave")} /> : null}
        </>
      ) : null}
    </div>
  );
}

function StayMenu({ base, enabled, onPlaced }: { base: string; enabled: boolean; onPlaced: () => void }) {
  const { locale } = useSession();
  const t = orderText(locale);
  const { data, problem } = usePolling<Menu>(`${base}/menu`, 60_000);
  return (
    <div className="grid gap-4">
      <Problem text={problem} />
      {!enabled ? <p className="rounded-lg bg-warn-bg px-4 py-3 text-warn">{t.paused}</p> : null}
      {data ? <MenuView menu={data} locale={locale} ordering={enabled ? { path: `${base}/orders`, quote: `${base}/orders/quote`, kind: "room", confirmed: false, onPlaced } : undefined} /> : null}
    </div>
  );
}

function OrdersTab({ base, placed }: { base: string; placed: boolean }) {
  const { locale } = useSession();
  const t = orderText(locale);
  const { data, problem } = usePolling<Orders>(`${base}/orders`);
  const from = { tablet: t.from_tablet, phone: t.from_phone, staff: t.from_staff };
  return (
    <div className="grid gap-3">
      <Problem text={problem} />
      {placed ? <p role="status" className="rounded-lg bg-good-bg px-4 py-3 text-good">{t.ordered}</p> : null}
      {data && !data.data.length ? <p className="text-muted">{t.no_orders}</p> : null}
      {data?.data.map((o) => (
        <article key={o.id} className={card}>
          <p className="flex justify-between gap-3 font-semibold">
            <span>#{o.number} · {STEP[locale]?.[o.status] ?? o.status}</span>
            <span className="tabular-nums">{formatMoney(o.total, locale)}</span>
          </p>
          <p className="mt-1 text-sm text-muted">{o.items.map((i) => `${i.quantity}× ${i.name}`).join(", ")}</p>
          <p className="mt-1 text-xs text-muted">
            {from[o.placed_on]}
            {o.service.amount_minor ? ` · ${o.service_bp / 100}% ${t.service_included_short}` : ""}
          </p>
          {o.decline_reason ? <p className="mt-1 text-sm text-crit">{o.decline_reason}</p> : null}
        </article>
      ))}
    </div>
  );
}

function Bill({ base, stay, busy, onTip, onLeave }: { base: string; stay: Summary; busy: boolean; onTip: (tip: Money | null) => Promise<void>; onLeave: (wanted: boolean) => Promise<void> }) {
  const { locale } = useSession();
  const t = orderText(locale);
  const { data, problem } = usePolling<Folio>(`${base}/folio`);
  const pay = usePayOptions(base).data;
  const online = Boolean(pay?.available);
  if (!data) return <Problem text={problem} />;
  const totals = data.totals as Record<string, Money | undefined>;
  const groups = [
    { label: t.accommodation, key: "accommodation", lines: data.accommodation },
    { label: t.food, key: "food_and_beverage", lines: data.food_and_beverage },
    { label: t.other, key: "other", lines: data.other },
    { label: t.paid, key: "paid", lines: data.payments },
  ];
  const balance = totals.balance;
  return (
    <div className="grid gap-4">
      <section className={card}>
        <dl className="grid gap-3">
          {groups.map((g) =>
            g.lines.length ? (
              <details key={g.key}>
                <summary className="flex min-h-11 cursor-pointer items-center justify-between gap-4">
                  <span>{g.label}</span>
                  <span className="tabular-nums">{formatMoney(totals[g.key], locale)}</span>
                </summary>
                <ul className="mt-1 grid gap-1 border-l-2 border-line pl-3 text-sm text-muted">
                  {g.lines.map((l, i) => (
                    <li key={i} className="flex justify-between gap-3">
                      <span>{l.date} · {l.description}</span>
                      <span className="tabular-nums">{formatMoney(l.amount, locale)}</span>
                    </li>
                  ))}
                </ul>
              </details>
            ) : null,
          )}
          <Row label={t.balance} value={formatMoney(balance, locale)} strong />
        </dl>
        {online ? null : <p className="mt-3 text-sm text-muted">{t.settle}</p>}
      </section>
      {stay.tips.mode !== "off" && balance ? (
        <TipChoice base={balance} offered={stay.tip_offer} suggested={stay.tips.suggested_bp} text={online ? payText(locale).tip_with : t.tip_text} t={t} locale={locale} onChoose={onTip} />
      ) : null}
      {pay?.available ? <PayPanel base={base} options={pay} tip={stay.tip_offer} back="/my-stay" locale={locale} /> : null}
      {stay.check_out_requested_at ? (
        <>
          <p role="status" className="rounded-lg bg-good-bg px-4 py-3 text-good">{t.check_out_asked}</p>
          <button type="button" disabled={busy} className={secondary} onClick={() => onLeave(false)}>{t.take_back}</button>
        </>
      ) : (
        <button type="button" disabled={busy} className={primary} onClick={() => onLeave(true)}>{t.im_leaving}</button>
      )}
    </div>
  );
}

function InfoTab({ base, onRemove }: { base: string; onRemove?: () => void }) {
  const { locale } = useSession();
  const t = orderText(locale);
  const { data, problem } = usePolling<Info>(`${base}/info`, 300_000);
  return (
    <div className="grid gap-3">
      <Problem text={problem} />
      {data ? (
        <section className={card}>
          <p>{t.checkout_by} {data.checkout_time.slice(0, 5)}</p>
          {data.wifi_name ? <p>Wi-Fi: {data.wifi_name}</p> : null}
          {data.phone ? <p>{t.reception}: <a className="text-blue" href={`tel:${data.phone}`}>{data.phone}</a></p> : null}
        </section>
      ) : null}
      {data?.pages.map((p) => (
        <details key={p.title} className={card}>
          <summary className="min-h-8 cursor-pointer font-semibold">{p.title}</summary>
          <p className="mt-2 whitespace-pre-line">{p.body}</p>
        </details>
      ))}
      {onRemove ? <button type="button" className="justify-self-start text-sm text-crit hover:underline" onClick={onRemove}>{t.leave_stay}</button> : null}
    </div>
  );
}
