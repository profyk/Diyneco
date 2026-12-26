"use client";

import type { components } from "@diyneco/api-client";
import { useRef, useState } from "react";

import { formatMoney, type Money } from "../api";
import { call, problemText } from "../client";
import type { Locale } from "../i18n";
import { card, decimals, primary, Problem, Row, secondary } from "../ordering/parts";
import { usePolling } from "../ordering/usePolling";
import { leaveToPay } from "./pending";
import { payText } from "./text";

export type PayOptions = components["schemas"]["PayOptions"];
type Payment = components["schemas"]["GuestPaymentOut"];

export function usePayOptions(base: string | null) {
  return usePolling<PayOptions>(base ? `${base}/pay` : null, 10_000);
}

/** Pay the bill, or a share of it, on the provider's page. There is no card field here and there
 * never may be: the guest types those at the provider only (D121). */
export function PayPanel({ base, options, tip, back, locale }: {
  base: string;
  options: PayOptions;
  tip: Money | null;
  back: "/my-stay" | "/table";
  locale: Locale;
}) {
  const t = payText(locale);
  const due = options.due;
  const scale = 10 ** decimals(due.currency);
  const [own, setOwn] = useState<string | null>(null); // null: the whole bill
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const attempt = useRef<{ body: string; key: string } | null>(null);
  const money = (minor: number) => formatMoney({ amount_minor: minor, currency: due.currency }, locale);
  if (due.amount_minor <= 0) return <p role="status" className="rounded-lg bg-good-bg px-4 py-3 text-good">{t.nothing_due}</p>;
  const minor = own === null ? due.amount_minor : Math.round(Number(own.replace(",", ".")) * scale);
  const valid = Number.isFinite(minor) && minor > 0 && minor <= due.amount_minor;
  const total = minor + (tip?.amount_minor ?? 0);
  // Rounded up, so the shares always cover the bill; the last one pays what is left.
  const share = (n: number) => (Math.ceil(due.amount_minor / n) / scale).toFixed(decimals(due.currency));
  const pay = async () => {
    setBusy(true);
    setProblem(null);
    const body = { amount: { amount_minor: minor, currency: due.currency }, tip };
    // The same request again (a double tap, a lost answer) keeps its key and opens one checkout.
    const text = JSON.stringify(body);
    if (attempt.current?.body !== text) attempt.current = { body: text, key: crypto.randomUUID() };
    try {
      const p = await call<Payment>("POST", `${base}/pay`, body, { idem: attempt.current.key });
      if (p.checkout_url) leaveToPay({ payment: p.id, back }, p.checkout_url);
    } catch (e) {
      attempt.current = null;
      setProblem(problemText(e));
      setBusy(false);
    }
  };
  return (
    <section className={card} aria-label={t.title}>
      <h3 className="font-display text-lg font-semibold">{t.title}</h3>
      {options.test_mode ? <p className="mt-2 rounded-lg bg-warn-bg px-4 py-3 text-sm text-warn">{t.test}</p> : null}
      {options.wait ? (
        <p role="status" className="mt-3 rounded-lg bg-warn-bg px-4 py-3 text-warn">{options.wait}</p>
      ) : (
        <>
          <div className="mt-3 flex flex-wrap gap-2">
            <button type="button" aria-pressed={own === null} className={own === null ? primary : secondary} onClick={() => setOwn(null)}>{t.all}</button>
            {[2, 3, 4].map((n) => (
              <button key={n} type="button" className={secondary} onClick={() => setOwn(share(n))}>{t.split.replace("{n}", String(n))}</button>
            ))}
            <button type="button" aria-pressed={own !== null} className={own !== null ? primary : secondary} onClick={() => setOwn(own ?? "")}>{t.part}</button>
          </div>
          {own !== null ? (
            <label className="mt-3 grid gap-1">
              <span className="text-sm text-muted">{t.amount} ({due.currency})</span>
              <input inputMode="decimal" autoComplete="off" value={own} onChange={(e) => setOwn(e.target.value)} className="min-h-12 rounded-lg border border-line bg-surface px-4 text-lg text-ink" />
              {own && !valid ? <span className="text-sm text-crit">{t.too_much.replace("{a}", formatMoney(due, locale))}</span> : null}
            </label>
          ) : null}
          {valid ? (
            <dl className="mt-4 grid gap-2">
              {tip?.amount_minor ? <Row label={t.tip_line} value={formatMoney(tip, locale)} /> : null}
              <Row label={t.you_pay} value={money(total)} strong />
            </dl>
          ) : null}
          <button type="button" disabled={busy || !valid} className={`mt-4 w-full ${primary}`} onClick={pay}>
            {busy ? t.opening : t.pay.replace("{a}", valid ? money(total) : "")}
          </button>
          <p className="mt-3 text-sm text-muted">{t.secure.replace("{p}", options.provider ?? "")}</p>
          <p className="mt-1 text-sm text-muted">{t.methods}: {options.methods.join(", ")}</p>
        </>
      )}
      <div className="mt-3"><Problem text={problem} /></div>
    </section>
  );
}
