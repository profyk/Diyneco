"use client";

import type { components } from "@diyneco/api-client";
import { useState } from "react";

import { call, problemText } from "../client";
import { card, primary, Problem, secondary } from "../ordering/parts";
import { orderText } from "../ordering/text";
import { usePolling } from "../ordering/usePolling";
import { useSession } from "../Session";

type Create = components["schemas"]["GuestRequestCreate"];
type List = components["schemas"]["GuestRequestList"];
type Kind = Create["kind"];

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
const STATUS = {
  en: { open: "Sent", acknowledged: "Seen by the team", in_progress: "On the way", done: "Done", cancelled: "Cancelled" },
  pt: { open: "Enviado", acknowledged: "Visto pela equipa", in_progress: "A caminho", done: "Concluído", cancelled: "Cancelado" },
  fr: { open: "Envoyée", acknowledged: "Vue par l'équipe", in_progress: "En route", done: "Terminée", cancelled: "Annulée" },
};

/** The next time the clock shows hh:mm; a guest asking is at the hotel, so phone time is hotel time. */
function nextAt(hhmm: string): string {
  const [h, m] = hhmm.split(":").map(Number);
  const d = new Date();
  d.setHours(h ?? 0, m ?? 0, 0, 0);
  if (d.getTime() < Date.now() - 60_000) d.setDate(d.getDate() + 1);
  return d.toISOString();
}

export function Requests({ base }: { base: string }) {
  const { locale } = useSession();
  const t = orderText(locale);
  const { data, problem, reload } = usePolling<List>(`${base}/requests`);
  const [asking, setAsking] = useState<(typeof KINDS)[number] | null>(null);
  const [note, setNote] = useState("");
  const [time, setTime] = useState("07:00");
  const [failed, setFailed] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const label = (kind: string) => KINDS.find((k) => k.kind === kind)?.[locale] ?? kind;
  const run = async (work: () => Promise<unknown>) => {
    setBusy(true);
    setFailed(null);
    try {
      await work();
      setAsking(null);
      setNote("");
      await reload();
    } catch (e) {
      setFailed(problemText(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="grid gap-4">
      <h3 className="font-display text-lg font-semibold">{t.how_help}</h3>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
        {KINDS.map((k) => (
          <button key={k.kind} type="button" aria-pressed={asking?.kind === k.kind} className={`${asking?.kind === k.kind ? primary : secondary} py-3 text-left`} onClick={() => { setAsking(k); setTime(k.time ?? "07:00"); }}>
            {k[locale]}
          </button>
        ))}
      </div>
      {asking ? (
        <form
          className={`${card} grid gap-3`}
          onSubmit={(e) => {
            e.preventDefault();
            const body: Create = { kind: asking.kind, note: note.trim() || null, due_at: asking.time ? nextAt(time) : null };
            void run(() => call("POST", `${base}/requests`, body, { idem: true }));
          }}
        >
          <p className="font-semibold">{asking[locale]}</p>
          {asking.time ? (
            <label className="grid gap-1 text-sm">
              {t.time}
              <input type="time" required value={time} onChange={(e) => setTime(e.target.value)} className="min-h-12 rounded-lg border border-line bg-surface px-3 text-lg" />
            </label>
          ) : null}
          <label className="grid gap-1 text-sm">
            {t.note}
            <textarea rows={2} maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} className="rounded-lg border border-line bg-surface p-3 text-base" />
          </label>
          <button disabled={busy} className={primary}>{asking[locale]}</button>
        </form>
      ) : null}
      <Problem text={failed ?? problem} />
      <ul className="grid gap-2">
        {data?.data.map((r) => (
          <li key={r.id} className={`${card} flex flex-wrap items-center justify-between gap-2`}>
            <span>
              <span className="font-semibold">{label(r.kind)}</span>
              {r.note ? <span className="block text-sm text-muted">{r.note}</span> : null}
            </span>
            <span className="flex items-center gap-3 text-sm">
              {STATUS[locale][r.status as keyof (typeof STATUS)["en"]] ?? r.status}
              {r.status === "open" ? <button type="button" disabled={busy} className="text-crit hover:underline" onClick={() => run(() => call("POST", `${base}/requests/${r.id}/cancel`, undefined, { idem: true }))}>{t.cancel}</button> : null}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}
