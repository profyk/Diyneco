"use client";

import { useState } from "react";

import { ErrorNotice } from "./overlays";
import { Badge, Button, Card, CardHeader, Field, Input, Select } from "./primitives";

/** Service and tip rules (D119), edited by Diyneco for everyone and by each property for itself. */
export type TipRule = {
  area: "room_service" | "restaurant" | "extras";
  mode: "included" | "ask" | "off";
  percent_bp: number;
  suggested_bp: number[];
  own: boolean;
};
export type TipRuleInput = Pick<TipRule, "mode" | "percent_bp" | "suggested_bp">;

const AREA: Record<TipRule["area"], { title: string; text: string }> = {
  room_service: { title: "Room service", text: "Every order brought to a room." },
  restaurant: { title: "Restaurants and bars", text: "Every table bill and bar tab." },
  extras: { title: "Spa, activities and the stay", text: "Always the guest's choice: it can be suggested, never added." },
};

export function tipRuleText(r: TipRule): string {
  if (r.mode === "included") return `${r.percent_bp / 100}% is added to every bill, shown as its own line, and guests are told before they order.`;
  if (r.mode === "ask") return r.suggested_bp.length ? `Guests are asked for a tip of their choice; ${r.suggested_bp.map((x) => `${x / 100}%`).join(", ")} suggested.` : "Guests are asked for a tip of their choice.";
  return "Nothing is added and guests are not asked.";
}

export function TipRules({ rules, editable, defaults, onSave, onReset }: {
  rules: TipRule[];
  editable: boolean;
  /** Diyneco's own page: there is no default to go back to. */
  defaults?: boolean;
  onSave: (area: TipRule["area"], rule: TipRuleInput) => Promise<unknown>;
  onReset?: (area: TipRule["area"]) => Promise<unknown>;
}) {
  return (
    <div className="grid gap-4">
      {rules.map((r) => (
        <RuleCard key={`${r.area}-${r.mode}-${r.percent_bp}-${r.suggested_bp.join()}-${r.own}`} rule={r} editable={editable} defaults={defaults} onSave={onSave} onReset={onReset} />
      ))}
    </div>
  );
}

function RuleCard({ rule, editable, defaults, onSave, onReset }: { rule: TipRule } & Omit<Parameters<typeof TipRules>[0], "rules">) {
  const [mode, setMode] = useState(rule.mode);
  const [percent, setPercent] = useState(String((rule.percent_bp || 1000) / 100));
  const [suggested, setSuggested] = useState(rule.suggested_bp.map((x) => x / 100).join(", "));
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const bp = Math.round(Number(percent.replace(",", ".")) * 100);
  const list = suggested.split(/[,;\s]+/).filter(Boolean).map((x) => Math.round(Number(x) * 100));
  const bad = (mode === "included" && !(bp > 0 && bp <= 3000)) || (mode === "ask" && (list.length > 4 || list.some((x) => !(x >= 1 && x <= 5000))));
  const run = async (work: () => Promise<unknown>) => {
    setBusy(true);
    setError(null);
    try {
      await work();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  const { title, text } = AREA[rule.area];
  return (
    <Card>
      <CardHeader title={title} description={text} actions={defaults ? undefined : <Badge tone={rule.own ? "info" : "neutral"}>{rule.own ? "Your rule" : "Diyneco's default"}</Badge>} />
      <div className="grid gap-4 px-5 pb-5">
        <p className="text-sm text-ink">{tipRuleText(rule)}</p>
        {editable ? (
          <form
            className="flex flex-wrap items-end gap-3"
            onSubmit={(e) => {
              e.preventDefault();
              void run(() => onSave(rule.area, { mode, percent_bp: mode === "included" ? bp : 0, suggested_bp: mode === "ask" ? list : [] }));
            }}
          >
            <Field label="Rule">
              {(p) => (
                <Select {...p} value={mode} onChange={(e) => setMode(e.target.value as TipRule["mode"])}>
                  {rule.area === "extras" ? null : <option value="included">Included in the bill</option>}
                  <option value="ask">Ask for a tip of their choice</option>
                  <option value="off">Neither</option>
                </Select>
              )}
            </Field>
            {mode === "included" ? <Field label="Percent (up to 30)">{(p) => <Input {...p} inputMode="decimal" className="w-28" value={percent} onChange={(e) => setPercent(e.target.value)} />}</Field> : null}
            {mode === "ask" ? <Field label="Suggested percentages">{(p) => <Input {...p} placeholder="10, 15, 20" className="w-40" value={suggested} onChange={(e) => setSuggested(e.target.value)} />}</Field> : null}
            <Button type="submit" disabled={bad || busy}>Save</Button>
            {rule.own && onReset ? <Button type="button" variant="secondary" disabled={busy} onClick={() => run(() => onReset(rule.area))}>Use Diyneco&apos;s default</Button> : null}
          </form>
        ) : null}
        <ErrorNotice error={error} />
      </div>
    </Card>
  );
}
