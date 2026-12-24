import { useLocalSearchParams, useRouter } from "expo-router";
import { useState } from "react";

import { call, newKey, problemText, query, type Schemas } from "@/lib/api";
import { addDays, today } from "@/lib/dates";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { Button, Card, Chip, DateField, Input, Loading, Notice, Screen, SignInNeeded, Stepper, T, Wrap } from "@/ui";

type Made = Schemas["TravellerReservation"];

/** Reserve a table. The server checks everything again when the guest confirms. */
export default function Reserve() {
  const { customer, t } = useSession();
  const router = useRouter();
  const { slug, outlet: id } = useLocalSearchParams<{ slug: string; outlet: string }>();
  const base = `/marketplace/properties/${encodeURIComponent(slug)}/outlets`;
  const list = useApi<Schemas["OutletList"]>(base);
  const outlet = list.data?.data.find((o) => o.id === id);
  const [date, setDate] = useState(addDays(today(), 1));
  const [party, setParty] = useState(2);
  const [time, setTime] = useState("");
  const [table, setTable] = useState("");
  const [occasion, setOccasion] = useState("");
  const [requests, setRequests] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [done, setDone] = useState<Made | null>(null);
  const people = outlet ? Math.min(Math.max(party, outlet.min_party), outlet.max_party) : party;
  const slots = useApi<Schemas["AvailabilityOut"]>(outlet ? query(`${base}/${id}/availability`, { date, party: people }) : null);
  if (done) {
    return (
      <Screen>
        <Card>
          <T kind="title">✓ {done.status === "pending_approval" ? t.table_requested : t.table_booked}</T>
          <T selectable kind="strong">{t.reference}: {done.reference}</T>
          <T kind="muted">{done.outlet.name} · {done.local_date} {done.local_time.slice(0, 5)} · {done.party_size} {t.guests.toLowerCase()}</T>
          <Button title={t.my_tables} onPress={() => router.dismissTo("/account")} />
        </Card>
      </Screen>
    );
  }
  if (!outlet) return <Screen><Loading problem={list.problem ?? (list.data ? t.closed : null)} retry={list.reload} /></Screen>;
  const slot = slots.data?.slots.find((s) => s.time === time && s.available);
  const free = slot?.resources ?? [];
  const reserve = async () => {
    setBusy(true);
    setProblem(null);
    try {
      const chosen = free.some((r) => r.id === table) ? [table] : null;
      setDone(await call<Made>("POST", "/customer/reservations", { slug, outlet_id: id, date, time, party_size: people, resource_ids: chosen, occasion: occasion.trim() || null, special_requests: requests.trim() || null }, { key: newKey() }));
    } catch (e) {
      const text = problemText(e);
      await slots.reload(); // someone may have taken it: show what is free now
      setProblem(text);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Screen>
      <T kind="title">{outlet.name}</T>
      <DateField label={t.date} value={date} onChange={(d) => { setDate(d); setTime(""); setTable(""); }} />
      <Stepper label={t.guests} value={people} min={outlet.min_party} max={outlet.max_party} onChange={(n) => { setParty(n); setTable(""); }} />
      <T kind="strong">{t.time}</T>
      {!slots.data ? <Loading problem={slots.problem} retry={slots.reload} /> : slots.data.slots.some((s) => s.available) ? (
        <Wrap>{slots.data.slots.filter((s) => s.available).map((s) => <Chip key={s.time} title={s.time.slice(0, 5)} on={s.time === time} onPress={() => { setTime(s.time); setTable(""); }} />)}</Wrap>
      ) : <T kind="muted">{t.no_times}</T>}
      {slot && outlet.guest_selects_resource ? (
        <>
          <T kind="strong">{t.choose_table}</T>
          <Wrap>
            <Chip title={t.any_table} on={!table} onPress={() => setTable("")} />
            {free.map((r) => <Chip key={r.id} title={[r.label, `${r.max_capacity} ${t.seats}`, r.zone].filter(Boolean).join(" · ")} on={table === r.id} onPress={() => setTable(r.id)} />)}
          </Wrap>
        </>
      ) : null}
      {customer ? (
        <>
          <Input label={t.occasion} value={occasion} onChangeText={setOccasion} maxLength={60} />
          <Input label={t.special_requests} value={requests} onChangeText={setRequests} maxLength={1000} multiline />
          <Notice text={problem} />
          <Button title={t.reserve_table} busy={busy} disabled={!slot} onPress={reserve} />
        </>
      ) : <SignInNeeded next={query("/reserve", { slug, outlet: id })} />}
      <T kind="small">{t.free_cancel_hours.replace("{n}", String(outlet.cancel_free_hours))} {outlet.policy_note}</T>
    </Screen>
  );
}
