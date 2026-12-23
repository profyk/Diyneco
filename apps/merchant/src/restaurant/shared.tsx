"use client";

import { type components, currencySymbol, type Money, money, ok, parseAmount } from "@diyneco/api-client";
import { Field, Input, Select } from "@diyneco/shared-ui";
import { useQuery } from "@tanstack/react-query";

import { useSession } from "../session";

export type Outlet = components["schemas"]["OutletOut"];
export type Check = components["schemas"]["BillOut"];
export type Shift = components["schemas"]["ShiftOut"];

/** Restaurants and bars: the outlets that serve food and drink. */
export function useOutlets() {
  const { api } = useSession();
  return useQuery({
    queryKey: ["outlets"],
    queryFn: () => ok(api.GET("/api/v1/outlets")),
    select: (r) => r.data.filter((o) => o.kind === "restaurant" || o.kind === "bar"),
  });
}

export function OutletPicker({ outlets, value, onChange }: { outlets: Outlet[]; value: string; onChange: (id: string) => void }) {
  if (outlets.length < 2) return null;
  return (
    <Field label="Outlet">
      {(p) => (
        <Select {...p} value={value} onChange={(e) => onChange(e.target.value)}>
          {outlets.map((o) => (
            <option key={o.id} value={o.id}>{o.name}</option>
          ))}
        </Select>
      )}
    </Field>
  );
}

/** An amount of money, typed as the staff would write it. `minor` turns it into cents. */
export function AmountField({ label, value, onChange, currency, autoFocus }: { label: string; value: string; onChange: (v: string) => void; currency: string; autoFocus?: boolean }) {
  return (
    <Field label={`${label} (${currencySymbol(currency)})`}>
      {(p) => <Input {...p} inputMode="decimal" autoFocus={autoFocus} value={value} onChange={(e) => onChange(e.target.value)} />}
    </Field>
  );
}

export function minor(text: string, currency: string): Money | null {
  const n = parseAmount(text, currency);
  return n == null || n < 0 ? null : money(n, currency);
}

/** Stock quantities travel as whole thousandths of a unit; people see 1.5 kg. */
export function toMilli(text: string): number | null {
  const m = /^(\d{1,6})(?:[.,](\d{1,3}))?$/.exec(text.trim());
  return m ? Number(m[1]) * 1000 + Number((m[2] ?? "").padEnd(3, "0")) : null;
}
export function quantity(milli: number): string {
  return (milli / 1000).toLocaleString(undefined, { maximumFractionDigits: 3 });
}
