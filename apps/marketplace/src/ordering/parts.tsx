"use client";

import type { components } from "@diyneco/api-client";
import { useState } from "react";

import { formatMoney, type Money } from "../api";
import type { Locale } from "../i18n";
import type { OrderText } from "./text";

export type Rule = components["schemas"]["GratuityOut"];

export const card = "rounded-2xl border border-line bg-surface p-5";
export const primary = "min-h-12 rounded-lg bg-blue px-5 font-semibold text-white disabled:opacity-60";
export const secondary = "min-h-12 rounded-lg border border-line bg-surface px-5 font-semibold text-ink disabled:opacity-60";

/** What is added for the staff, said before anyone orders (D119). */
export function ServiceNote({ rule, t }: { rule: Rule; t: OrderText }) {
  if (rule.mode === "off") return null;
  return (
    <p className="rounded-xl border border-line bg-surface-2 px-4 py-3 text-sm text-ink">
      {rule.mode === "included" ? t.service_included.replace("{p}", String(rule.percent_bp / 100)) : t.service_none}
    </p>
  );
}

export function Problem({ text }: { text: string | null }) {
  return text ? (
    <p role="alert" className="rounded-lg bg-crit-bg p-3 text-sm text-crit">
      {text}
    </p>
  ) : null;
}

export function Row({ label, value, strong }: { label: string; value: string; strong?: boolean }) {
  return (
    <div className={`flex justify-between gap-4 ${strong ? "border-t border-line pt-3 text-lg font-semibold" : "text-muted"}`}>
      <dt>{label}</dt>
      <dd className="tabular-nums">{value}</dd>
    </div>
  );
}

export const decimals = (currency: string) => new Intl.NumberFormat("en", { style: "currency", currency }).resolvedOptions().maximumFractionDigits ?? 2;

/** A tip of the guest's choice. The suggestions are worked out from `base`; the server and the
 * person taking the payment decide nothing for the guest: no choice is preselected. */
export function TipChoice({ base, offered, suggested, text, t, locale, onChoose }: {
  base: Money;
  offered: Money | null;
  suggested: number[];
  text: string;
  t: OrderText;
  locale: Locale;
  onChoose: (tip: Money | null) => Promise<void>;
}) {
  const [own, setOwn] = useState("");
  const [busy, setBusy] = useState(false);
  const scale = 10 ** decimals(base.currency);
  const choose = async (minor: number | null) => {
    setBusy(true);
    try {
      await onChoose(minor === null ? null : { amount_minor: minor, currency: base.currency });
      setOwn("");
    } finally {
      setBusy(false);
    }
  };
  // Whole units: nobody tips R31.47.
  const options = [...new Set(suggested.map((bp) => Math.round((base.amount_minor * bp) / 10000 / scale) * scale))].filter((x) => x > 0);
  const typed = Math.round(Number(own.replace(",", ".")) * scale);
  return (
    <section className={card} aria-label={t.tip_title}>
      <h3 className="font-display text-lg font-semibold">{t.tip_title}</h3>
      <p className="mt-1 text-sm text-muted">{text}</p>
      {offered ? <p role="status" className="mt-3 font-semibold text-good">{t.tip_saved.replace("{a}", formatMoney(offered, locale))}</p> : null}
      <div className="mt-3 flex flex-wrap gap-2">
        {options.map((x) => (
          <button key={x} type="button" disabled={busy} aria-pressed={offered?.amount_minor === x} className={offered?.amount_minor === x ? primary : secondary} onClick={() => choose(x)}>
            {formatMoney({ amount_minor: x, currency: base.currency }, locale)}
          </button>
        ))}
        {offered ? (
          <button type="button" disabled={busy} className={secondary} onClick={() => choose(null)}>
            {t.no_tip}
          </button>
        ) : null}
      </div>
      <form
        className="mt-3 flex gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (typed > 0) void choose(typed);
        }}
      >
        <label className="flex-1 text-sm">
          <span className="sr-only">{t.other_amount}</span>
          <input inputMode="decimal" placeholder={`${t.other_amount} (${base.currency})`} value={own} onChange={(e) => setOwn(e.target.value)} className="min-h-12 w-full rounded-lg border border-line bg-surface px-3" />
        </label>
        <button disabled={busy || !(typed > 0)} className={secondary}>
          OK
        </button>
      </form>
    </section>
  );
}
