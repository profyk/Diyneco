/** One stay on the guest's phone: the same menu, orders, requests and bill as the room tablet (D118). */
import { orderText } from "@words/ordering/text";
import { payText } from "@words/pay/text";
import { useState } from "react";
import { Linking } from "react-native";

import { PayPanel, TipChoice, usePayOptions } from "@/features/bill";
import { MenuView } from "@/features/menu";
import { call, newKey, problemText, type Schemas } from "@/lib/api";
import { formatMoney, type Money } from "@/lib/money";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { Button, Card, Chip, Input, Loading, Notice, Row, Strip, T, Wrap } from "@/ui";

type Summary = Schemas["MyStay"];
type Kind = Schemas["GuestRequestCreate"]["kind"];
type Tab = "menu" | "orders" | "requests" | "bill" | "info";

const STEP: Record<string, Record<string, string>> = {
  en: { PENDING_APPROVAL: "Waiting for the hotel", NEW: "Received", ACCEPTED: "Accepted", PREPARING: "Being prepared", READY: "Ready", ASSIGNED: "Ready", PICKED_UP: "On its way", DELIVERED: "Delivered", CLOSED: "Delivered", DECLINED: "Not accepted", CANCELLED: "Cancelled" },
  pt: { PENDING_APPROVAL: "À espera do hotel", NEW: "Recebido", ACCEPTED: "Aceite", PREPARING: "Em preparação", READY: "Pronto", ASSIGNED: "Pronto", PICKED_UP: "A caminho", DELIVERED: "Entregue", CLOSED: "Entregue", DECLINED: "Não aceite", CANCELLED: "Cancelado" },
  fr: { PENDING_APPROVAL: "En attente de l'hôtel", NEW: "Reçue", ACCEPTED: "Acceptée", PREPARING: "En préparation", READY: "Prête", ASSIGNED: "Prête", PICKED_UP: "En route", DELIVERED: "Livrée", CLOSED: "Livrée", DECLINED: "Refusée", CANCELLED: "Annulée" },
};
const KINDS: { kind: Kind; time?: string; en: string; pt: string; fr: string }[] = [
  { kind: "towels", en: "Fresh towels", pt: "Toalhas limpas", fr: "Serviettes propres" },
  { kind: "toiletries", en: "Toiletries", pt: "Artigos de higiene", fr: "Articles de toilette" },
  { kind: "pillows", en: "Pillows or blankets", pt: "Almofadas ou cobertores", fr: "Oreillers ou couvertures" },
  { kind: "cleaning", en: "Clean my room", pt: "Limpar o quarto", fr: "Faire la chambre" },
  { kind: "turndown", en: "Turndown", pt: "Preparar a cama", fr: "Préparer le lit" },
  { kind: "maintenance", en: "Something is broken", pt: "Algo está avariado", fr: "Quelque chose est en panne" },
  { kind: "wake_up", time: "07:00", en: "Wake-up call", pt: "Chamada para acordar", fr: "Réveil" },
  { kind: "late_checkout", time: "12:00", en: "Late checkout", pt: "Check-out tardio", fr: "Départ tardif" },
  { kind: "luggage", en: "Help with luggage", pt: "Ajuda com a bagagem", fr: "Aide pour les bagages" },
  { kind: "other", en: "Something else", pt: "Outra coisa", fr: "Autre chose" },
];
const REQUEST: Record<string, Record<string, string>> = {
  en: { open: "Sent", acknowledged: "Seen by the team", in_progress: "On the way", done: "Done", cancelled: "Cancelled" },
  pt: { open: "Enviado", acknowledged: "Visto pela equipa", in_progress: "A caminho", done: "Concluído", cancelled: "Cancelado" },
  fr: { open: "Envoyée", acknowledged: "Vue par l'équipe", in_progress: "En route", done: "Terminée", cancelled: "Annulée" },
};

export function Stay({ stay, onChange }: { stay: Summary; onChange: () => Promise<void> }) {
  const { locale } = useSession();
  const t = orderText(locale);
  const base = `/customer/stays/${stay.id}`;
  const here = stay.state !== "upcoming";
  const [tab, setTab] = useState<Tab>("menu");
  const [placed, setPlaced] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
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
    <>
      <Card>
        <T kind="heading">{stay.hotel}</T>
        <T kind="muted">{stay.room ? `${t.room} ${stay.room} · ` : ""}{stay.arrival_date} – {stay.departure_date} · {t.checkout_by} {stay.checkout_time.slice(0, 5)}</T>
        {here ? <T kind="small">{t.same_bill}</T> : (
          <>
            {stay.check_in_requested_at ? (
              <>
                <Notice tone="good" text={t.check_in_asked} />
                <Button tone="secondary" busy={busy} title={t.take_back} onPress={() => void act("check-in", { wanted: false })} />
              </>
            ) : stay.can_check_in ? <Button busy={busy} title={t.im_here} onPress={() => void act("check-in", { wanted: true })} /> : null}
            <T kind="muted">{t.upcoming}</T>
          </>
        )}
        <Notice text={problem} />
      </Card>
      {here ? (
        <>
          <Strip>{(["menu", "orders", "requests", "bill", "info"] as const).map((x) => <Chip key={x} title={t[x]} on={tab === x} onPress={() => { setTab(x); setPlaced(false); }} />)}</Strip>
          {tab === "menu" ? <StayMenu base={base} enabled={stay.ordering_enabled} onPlaced={() => { setPlaced(true); setTab("orders"); }} /> : null}
          {tab === "orders" ? <Orders base={base} placed={placed} /> : null}
          {tab === "requests" ? <Requests base={base} /> : null}
          {tab === "bill" ? <Bill base={base} stay={stay} busy={busy} onTip={(tip) => act("tip", { tip })} onLeave={(wanted) => act("check-out", { wanted })} /> : null}
          {tab === "info" ? <Info base={base} onRemove={stay.booked_by_me ? undefined : () => void act("leave")} /> : null}
        </>
      ) : null}
    </>
  );
}

function StayMenu({ base, enabled, onPlaced }: { base: string; enabled: boolean; onPlaced: () => void }) {
  const t = orderText(useSession().locale);
  const { data, problem, reload } = useApi<Schemas["GuestMenu"]>(`${base}/menu`, 60_000);
  if (!data) return <Loading problem={problem} retry={reload} />;
  return (
    <>
      {enabled ? null : <Notice tone="warn" text={t.paused} />}
      <MenuView menu={data} ordering={enabled ? { path: `${base}/orders`, quote: `${base}/orders/quote`, kind: "room", confirmed: false, onPlaced } : undefined} />
    </>
  );
}

function Orders({ base, placed }: { base: string; placed: boolean }) {
  const { locale } = useSession();
  const t = orderText(locale);
  const { data, problem, reload } = useApi<Schemas["OrderList"]>(`${base}/orders`, 10_000);
  const from = { tablet: t.from_tablet, phone: t.from_phone, staff: t.from_staff };
  if (!data) return <Loading problem={problem} retry={reload} />;
  return (
    <>
      {placed ? <Notice tone="good" text={t.ordered} /> : null}
      {data.data.length ? null : <T kind="muted">{t.no_orders}</T>}
      {data.data.map((o) => (
        <Card key={o.id}>
          <Row strong label={`#${o.number} · ${STEP[locale]?.[o.status] ?? o.status}`} value={formatMoney(o.total, locale)} />
          <T kind="muted">{o.items.map((i) => `${i.quantity}× ${i.name}`).join(", ")}</T>
          <T kind="small">{from[o.placed_on]}{o.service.amount_minor ? ` · ${o.service_bp / 100}% ${t.service_included_short}` : ""}</T>
          {o.decline_reason ? <Notice text={o.decline_reason} /> : null}
        </Card>
      ))}
    </>
  );
}

/** The next time the clock shows hh:mm; a guest asking is at the hotel, so phone time is hotel time. */
function nextAt(hhmm: string): string | null {
  const m = /^([01]?\d|2[0-3])[:.h]([0-5]\d)$/.exec(hhmm.trim());
  if (!m) return null;
  const d = new Date();
  d.setHours(Number(m[1]), Number(m[2]), 0, 0);
  if (d.getTime() < Date.now() - 60_000) d.setDate(d.getDate() + 1);
  return d.toISOString();
}

function Requests({ base }: { base: string }) {
  const { locale } = useSession();
  const t = orderText(locale);
  const { data, problem, reload } = useApi<Schemas["GuestRequestList"]>(`${base}/requests`, 10_000);
  const [asking, setAsking] = useState<(typeof KINDS)[number] | null>(null);
  const [note, setNote] = useState("");
  const [time, setTime] = useState("07:00");
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  const run = async (path: string, body?: unknown) => {
    setBusy(true);
    setFailed(null);
    try {
      await call("POST", `${base}/requests${path}`, body, { key: newKey() });
      setAsking(null);
      setNote("");
      await reload();
    } catch (e) {
      setFailed(problemText(e));
    } finally {
      setBusy(false);
    }
  };
  const due = asking?.time ? nextAt(time) : null;
  return (
    <>
      <T kind="heading">{t.how_help}</T>
      <Wrap>{KINDS.map((k) => <Chip key={k.kind} title={k[locale]} on={asking?.kind === k.kind} onPress={() => { setAsking(k); setTime(k.time ?? "07:00"); }} />)}</Wrap>
      {asking ? (
        <Card>
          <T kind="strong">{asking[locale]}</T>
          {asking.time ? <Input label={t.time} value={time} onChangeText={setTime} keyboardType="numbers-and-punctuation" maxLength={5} /> : null}
          <Input label={t.note} value={note} onChangeText={setNote} maxLength={300} multiline />
          <Button title={asking[locale]} busy={busy} disabled={Boolean(asking.time) && !due} onPress={() => void run("", { kind: asking.kind, note: note.trim() || null, due_at: due })} />
        </Card>
      ) : null}
      <Notice text={failed ?? problem} />
      {data?.data.map((r) => (
        <Card key={r.id}>
          <Row strong label={KINDS.find((k) => k.kind === r.kind)?.[locale] ?? r.kind} value={REQUEST[locale]?.[r.status] ?? r.status} />
          {r.note ? <T kind="muted">{r.note}</T> : null}
          {r.status === "open" ? <Button tone="plain" title={t.cancel} disabled={busy} onPress={() => void run(`/${r.id}/cancel`)} /> : null}
        </Card>
      ))}
    </>
  );
}

function Bill({ base, stay, busy, onTip, onLeave }: { base: string; stay: Summary; busy: boolean; onTip: (tip: Money | null) => Promise<void>; onLeave: (wanted: boolean) => Promise<void> }) {
  const { locale } = useSession();
  const t = orderText(locale);
  const { data, problem, reload } = useApi<Schemas["GuestFolio"]>(`${base}/folio`, 10_000);
  const pay = usePayOptions(base);
  const [open, setOpen] = useState<string | null>(null);
  if (!data) return <Loading problem={problem} retry={reload} />;
  const totals = data.totals as Record<string, Money | undefined>;
  const groups = [
    { label: t.accommodation, key: "accommodation", lines: data.accommodation },
    { label: t.food, key: "food_and_beverage", lines: data.food_and_beverage },
    { label: t.other, key: "other", lines: data.other },
    { label: t.paid, key: "paid", lines: data.payments },
  ].filter((g) => g.lines.length);
  return (
    <>
      <Strip>{groups.map((g) => <Chip key={g.key} title={g.label} on={open === g.key} onPress={() => setOpen(open === g.key ? null : g.key)} />)}</Strip>
      <Card>
        {groups.map((g) => (open === g.key ? g.lines.map((l, i) => <Row key={`${g.key}${i}`} label={`${l.date} · ${l.description}`} value={formatMoney(l.amount, locale)} />) : <Row key={g.key} label={g.label} value={formatMoney(totals[g.key], locale)} />))}
        <Row strong label={t.balance} value={formatMoney(totals.balance, locale)} />
        {pay?.available ? null : <T kind="small">{t.settle}</T>}
      </Card>
      {stay.tips.mode !== "off" && totals.balance ? <TipChoice base={totals.balance} offered={stay.tip_offer} suggested={stay.tips.suggested_bp} text={pay?.available ? payText(locale).tip_with : t.tip_text} onChoose={onTip} /> : null}
      {pay?.available ? <PayPanel base={base} options={pay} tip={stay.tip_offer} back="/my-stay" /> : null}
      {stay.check_out_requested_at ? (
        <>
          <Notice tone="good" text={t.check_out_asked} />
          <Button tone="secondary" busy={busy} title={t.take_back} onPress={() => void onLeave(false)} />
        </>
      ) : <Button tone="secondary" busy={busy} title={t.im_leaving} onPress={() => void onLeave(true)} />}
    </>
  );
}

function Info({ base, onRemove }: { base: string; onRemove?: () => void }) {
  const t = orderText(useSession().locale);
  const { data, problem, reload } = useApi<Schemas["GuestInfo"]>(`${base}/info`);
  if (!data) return <Loading problem={problem} retry={reload} />;
  return (
    <>
      <Card>
        <T>{t.checkout_by} {data.checkout_time.slice(0, 5)}</T>
        {data.wifi_name ? <T selectable>Wi-Fi: {data.wifi_name}</T> : null}
        {data.phone ? <Button tone="secondary" icon="call-outline" title={`${t.reception}: ${data.phone}`} onPress={() => void Linking.openURL(`tel:${data.phone}`)} /> : null}
      </Card>
      {data.pages.map((p) => <Card key={p.title}><T kind="strong">{p.title}</T><T>{p.body}</T></Card>)}
      {onRemove ? <Button tone="danger" title={t.leave_stay} onPress={onRemove} /> : null}
    </>
  );
}
