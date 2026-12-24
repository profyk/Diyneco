export type Money = { amount_minor: number; currency: string };
const NONE = ["JPY", "KRW", "UGX", "RWF", "XAF", "XOF", "KMF", "MGA", "BIF", "DJF", "GNF", "VUV", "CLP", "PYG"];

export const decimals = (currency: string): number => (NONE.includes(currency) ? 0 : 2);

export function formatMoney(m: Money | null | undefined, locale = "en"): string {
  if (!m) return "";
  const digits = decimals(m.currency);
  const value = m.amount_minor / 10 ** digits;
  try {
    return new Intl.NumberFormat(locale, { style: "currency", currency: m.currency, maximumFractionDigits: digits }).format(value);
  } catch {
    return `${m.currency} ${value.toFixed(digits)}`;
  }
}

/** What someone typed, in minor units; null when it is not a plain amount. */
export function parseTyped(text: string, currency: string): number | null {
  const digits = decimals(currency);
  const clean = text.trim().replace(/\s/g, "").replace(",", ".");
  if (!new RegExp(digits ? `^\\d{1,9}(\\.\\d{1,${digits}})?$` : "^\\d{1,9}$").test(clean)) return null;
  const [whole = "0", part = ""] = clean.split(".");
  return Number(whole) * 10 ** digits + Number(part.padEnd(digits, "0") || 0);
}

/** One person's share, rounded up so the shares always cover the bill. */
export const share = (minor: number, people: number): number => Math.ceil(minor / people);
