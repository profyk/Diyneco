"use client";

import type { components } from "@diyneco/api-client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useEffect, useState } from "react";

import { call, problemText } from "../client";
import { codeFromAddress, forgetCode } from "../ordering/fragment";
import { card, primary, Problem, secondary } from "../ordering/parts";
import { orderText } from "../ordering/text";
import { usePolling } from "../ordering/usePolling";
import { useSession } from "../Session";
import { Stay } from "./Stay";

type MyStays = components["schemas"]["MyStays"];

/** The guest's phone during a stay, beside the room tablet (D118). The tablet's QR code opens
 * this page with the code after the #, which browsers never send to any server. */
export function MyStay() {
  const { customer, ready, locale } = useSession();
  const t = orderText(locale);
  const router = useRouter();
  const { data, problem, reload, setData } = usePolling<MyStays>(customer ? "/customer/stays" : null);
  const [code, setCode] = useState("");
  const [joinProblem, setJoinProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [chosen, setChosen] = useState<string | null>(null);

  useEffect(() => {
    const found = codeFromAddress("code");
    if (found) setCode(found);
  }, []);
  useEffect(() => {
    if (ready && !customer) router.replace("/account/sign-in?next=/my-stay");
  }, [ready, customer, router]);

  const join = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setJoinProblem(null);
    try {
      setData(await call<MyStays>("POST", "/customer/stays/join", { code }));
      setCode("");
      forgetCode("code");
      window.history.replaceState(null, "", "/my-stay");
    } catch (err) {
      setJoinProblem(problemText(err));
    } finally {
      setBusy(false);
    }
  };
  if (!ready || !customer) return <p className="p-10 text-center text-muted">…</p>;
  const stays = data?.data ?? [];
  const stay = stays.find((s) => s.id === chosen) ?? stays.find((s) => s.state !== "upcoming") ?? stays[0];
  return (
    <div className="mx-auto grid max-w-3xl gap-5 px-4 py-8">
      <h1 className="font-display text-2xl font-semibold">{t.my_stay}</h1>
      <Problem text={problem} />
      {stays.length > 1 ? (
        <div className="flex gap-2 overflow-x-auto">
          {stays.map((s) => (
            <button key={s.id} type="button" aria-pressed={s.id === stay?.id} onClick={() => setChosen(s.id)} className={s.id === stay?.id ? primary : secondary}>
              {s.hotel}
            </button>
          ))}
        </div>
      ) : null}
      {stay ? <Stay key={stay.id} stay={stay} onChange={reload} /> : null}
      {data && (!stays.length || code) ? (
        <section className={card}>
          {!stays.length ? <p className="font-semibold">{t.no_stays}</p> : null}
          <p className="mt-1 text-sm text-muted">{t.no_stays_how}</p>
          <form className="mt-4 flex flex-wrap gap-2" onSubmit={join}>
            <label className="min-w-48 flex-1 text-sm">
              {t.code_from_tablet}
              <input required minLength={8} maxLength={12} autoCapitalize="characters" autoComplete="off" value={code} onChange={(e) => setCode(e.target.value.toUpperCase())} className="mt-1 min-h-12 w-full rounded-lg border border-line bg-surface px-3 font-mono text-lg tracking-widest" />
            </label>
            <button disabled={busy} className={`${primary} self-end`}>
              {t.join}
            </button>
          </form>
          <div className="mt-3"><Problem text={joinProblem} /></div>
          {!stays.length ? <Link href="/account" className="mt-3 inline-block text-sm text-blue">{t.my_stays}</Link> : null}
        </section>
      ) : null}
    </div>
  );
}
