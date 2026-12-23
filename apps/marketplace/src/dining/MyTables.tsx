"use client";

import type { components } from "@diyneco/api-client";
import Link from "next/link";
import { useEffect, useState } from "react";

import { call, problemText } from "../client";
import { orderText } from "../ordering/text";
import { useSession } from "../Session";

type Reservation = components["schemas"]["TravellerReservation"];

/** The traveller's own table reservations, with cancelling. */
export function MyTables() {
  const { t, locale } = useSession();
  const [rows, setRows] = useState<Reservation[]>([]);
  const [asking, setAsking] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  useEffect(() => {
    call<{ data: Reservation[] }>("GET", "/customer/reservations").then((r) => setRows(r.data)).catch((e) => setProblem(problemText(e)));
  }, []);
  if (!rows.length && !problem) return null;
  return (
    <section className="mt-8">
      <h2 className="mb-3 font-display text-xl font-semibold">{t.my_tables}</h2>
      {problem ? <p role="alert" className="mb-3 rounded-lg bg-crit-bg p-3 text-sm text-crit">{problem}</p> : null}
      <ul className="grid gap-3">
        {rows.map((r) => (
          <li key={r.reference} className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-line bg-surface p-4">
            <div>
              <p className="font-semibold">
                {r.outlet.name}
                <span className="ml-2 rounded-full bg-surface-2 px-2 py-0.5 text-xs font-normal">{r.status.replace("_", " ")}</span>
              </p>
              <p className="text-sm text-muted">
                {r.property?.slug ? <Link href={`/stay/${r.property.slug}`} className="hover:underline">{r.property.name}</Link> : null} · {r.local_date} {r.local_time} · {r.party_size} {t.guests.toLowerCase()}
                {r.resources.length ? ` · ${t.table} ${r.resources.map((x) => x.label).join(" + ")}` : ""} · <span className="font-mono">{r.reference}</span>
              </p>
            </div>
            {r.table_token ? (
              <a href={`/table#t=${r.table_token}`} className="rounded-lg bg-blue px-4 py-2 font-semibold text-white">{orderText(locale).order_here}</a>
            ) : null}
            {["held", "pending_approval", "confirmed"].includes(r.status) && new Date(r.starts_at).getTime() > Date.now() ? (
              <button
                type="button"
                className="text-sm text-crit hover:underline"
                onBlur={() => setAsking(null)}
                onClick={async () => {
                  if (asking !== r.reference) return setAsking(r.reference);
                  try {
                    const updated = await call<Reservation>("POST", `/customer/reservations/${r.reference}/cancel`);
                    setRows(rows.map((x) => (x.reference === r.reference ? updated : x)));
                  } catch (e) {
                    setProblem(problemText(e));
                  }
                }}
              >
                {asking === r.reference ? t.cancel_sure : t.cancel_table}
              </button>
            ) : null}
          </li>
        ))}
      </ul>
    </section>
  );
}
