"use client";

import { type components, formatDate, formatMoney, ok, parseAmount } from "@diyneco/api-client";
import {
  Badge,
  Button,
  Card,
  CardHeader,
  Dialog,
  ErrorNotice,
  Field,
  Input,
  PageHeader,
  Select,
  Skeleton,
  Table,
  Td,
  Textarea,
  Th,
} from "@diyneco/shared-ui";
import { CountryPicker } from "@diyneco/shared-ui/countries";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { label, useAction } from "./common";
import { useSession } from "./session";

// Markets (D102): opening the marketplace country by country. Closed -> listing (properties can
// be verified) -> live (travellers can book). Live needs every launch check confirmed by a named
// person, with a note of how, and a confirmed document list. See docs/ecosystem/01-compliance-register.md.

type Market = components["schemas"]["MarketOut"];
type Status = Market["marketplace_status"];
type Item = Market["checklist"][number];
type DocKind = components["schemas"]["RequirementIn"]["kind"];

const TONES: Record<Status, "neutral" | "info" | "good"> = { closed: "neutral", listing: "info", live: "good" };
const STATUS_TEXT: Record<Status, string> = {
  closed: "Closed",
  listing: "Verifying properties",
  live: "Live: travellers can book",
};
const KINDS: Record<DocKind, string> = {
  business_registration: "Business registration",
  operating_authority: "Authority to operate (licence, zoning)",
  proof_of_address: "Proof of address",
  accommodation_licence: "Tourism registration or grading",
  representative_identity: "Representative's identity",
  proof_of_authority: "Proof of authority",
  bank_confirmation: "Bank confirmation",
  tax_registration: "Tax registration",
  other: "Other",
};

export function Markets() {
  const { api } = useSession();
  const [country, setCountry] = useState<string | null>(null);
  const list = useQuery({ queryKey: ["markets"], queryFn: () => ok(api.GET("/api/v1/admin/markets")) });
  const all = useQuery({ queryKey: ["admin-countries"], queryFn: () => ok(api.GET("/api/v1/admin/countries")) });
  return (
    <>
      <PageHeader
        title="Markets"
        description="Where the marketplace operates. A country goes live only when its legal and operational launch checks are confirmed."
      />
      <ErrorNotice error={list.error} />
      <div className="grid gap-6 xl:grid-cols-[22rem_1fr]">
        <Card>
          <CardHeader title="Countries" description="Open any country to start preparing it." />
          <div className="px-5 py-3">
            <CountryPicker countries={all.data?.data ?? []} value={country ?? ""} onChange={(c: string) => setCountry(c)} placeholder="Open a country" />
          </div>
          {list.isLoading ? <Skeleton className="m-5 h-24" /> : null}
          <Table>
            <thead>
              <tr>
                <Th>Country</Th>
                <Th>Status</Th>
                <Th>Checks</Th>
              </tr>
            </thead>
            <tbody>
              {(list.data?.data ?? []).map((m) => (
                <tr key={m.country} className={country === m.country ? "bg-surface-2" : undefined}>
                  <Td>
                    <button type="button" className="font-medium text-brand hover:underline" onClick={() => setCountry(m.country)}>
                      {m.name}
                    </button>
                  </Td>
                  <Td>
                    <Badge tone={TONES[m.marketplace_status]}>{label(m.marketplace_status)}</Badge>
                  </Td>
                  <Td className="tabular-nums">
                    {m.checks_done}/{m.checks_total}
                  </Td>
                </tr>
              ))}
            </tbody>
          </Table>
        </Card>
        {country ? <MarketDetail key={country} code={country} /> : <p className="text-sm text-muted">Choose a country.</p>}
      </div>
    </>
  );
}

function MarketDetail({ code }: { code: string }) {
  const { api } = useSession();
  const path = { params: { path: { code } } };
  const market = useQuery({ queryKey: ["market", code], queryFn: () => ok(api.GET("/api/v1/admin/markets/{code}", path)) });
  const [moving, setMoving] = useState<Status | null>(null);
  const confirm = useAction(() => ok(api.POST("/api/v1/admin/markets/{code}/requirements/confirm", path)), {
    success: "Document list confirmed.",
  });
  const remove = useAction(
    (id: string) =>
      ok(api.DELETE("/api/v1/admin/markets/{code}/requirements/{requirement_id}", { params: { path: { code, requirement_id: id } } })),
    { success: "Document removed from the list." },
  );
  if (market.isLoading) return <Skeleton className="h-96" />;
  if (market.error || !market.data) return <ErrorNotice error={market.error} />;
  const m = market.data;
  const next: Status[] = (["closed", "listing", "live"] as Status[]).filter((s) => s !== m.marketplace_status);
  return (
    <div className="grid gap-6">
      <Card>
        <CardHeader
          title={`${m.name} · ${m.currency}`}
          description={`Data region ${m.data_region}. ${STATUS_TEXT[m.marketplace_status]}${m.status_changed_at ? ` since ${formatDate(m.status_changed_at)}` : ""}.`}
          actions={
            <div className="flex flex-wrap gap-2">
              {next.map((s) => (
                <Button key={s} variant={s === "live" ? "primary" : "secondary"} onClick={() => setMoving(s)}>
                  {s === "closed" ? "Close" : s === "listing" ? "Verify properties only" : "Go live"}
                </Button>
              ))}
            </div>
          }
        />
        {m.live_blockers.length && m.marketplace_status !== "live" ? (
          <div className="px-5 py-3 text-sm">
            <p className="font-semibold">Before going live:</p>
            <ul className="mt-1 list-disc pl-5 text-muted">
              {m.live_blockers.map((b) => (
                <li key={b}>{b}</li>
              ))}
            </ul>
          </div>
        ) : null}
      </Card>

      <Card>
        <CardHeader title="Launch checklist" description="Each check needs a note saying how it was confirmed. Withdrawing a check pauses booking at once." />
        <ul className="divide-y divide-line">
          {m.checklist.map((c) => (
            <CheckRow key={c.item} code={code} check={c} />
          ))}
        </ul>
      </Card>

      <Card>
        <CardHeader
          title="Verification documents"
          description="What properties in this country must upload. Any change makes the list a draft until confirmed."
          actions={
            <div className="flex gap-2">
              <RequirementButton code={code} />
              <Button variant="secondary" disabled={m.requirements_confirmed || !m.requirements.length} onClick={() => confirm.mutate(undefined)}>
                {m.requirements_confirmed ? "Confirmed" : "Confirm list"}
              </Button>
            </div>
          }
        />
        <ErrorNotice error={confirm.error ?? remove.error} className="mx-5 mt-3" />
        <ul className="divide-y divide-line text-sm">
          {m.requirements.length === 0 ? <li className="px-5 py-4 text-muted">No documents listed yet.</li> : null}
          {m.requirements.map((r) => (
            <li key={r.id} className="flex flex-wrap items-center justify-between gap-2 px-5 py-3">
              <div>
                <span className="font-medium">{r.label}</span> {r.required ? <Badge tone="info">Required</Badge> : <Badge>Optional</Badge>}{" "}
                {r.draft ? <Badge tone="warn">Draft</Badge> : null}
                <div className="text-xs text-muted">
                  {KINDS[r.kind as DocKind] ?? r.kind}
                  {r.property_type ? ` · only for ${label(r.property_type)}` : ""}
                  {r.help ? ` · ${r.help}` : ""}
                </div>
              </div>
              <Button size="sm" variant="ghost" onClick={() => remove.mutate(r.id)}>
                Remove
              </Button>
            </li>
          ))}
        </ul>
      </Card>
      <ChargesCard code={code} currency={m.currency} />
      {moving ? <StatusDialog code={code} to={moving} onClose={() => setMoving(null)} /> : null}
    </div>
  );
}

function CheckRow({ code, check }: { code: string; check: Item }) {
  const { api } = useSession();
  const [note, setNote] = useState(check.note ?? "");
  const set = useAction(
    (done: boolean) =>
      ok(
        api.PUT("/api/v1/admin/markets/{code}/checks/{item}", {
          params: { path: { code, item: check.item as never } },
          body: { done, note: note.trim() || null },
        }),
      ),
    { success: (r) => `Checklist updated. ${label(r.marketplace_status)}.` },
  );
  return (
    <li className="px-5 py-3">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0 flex-1">
          <p className="text-sm">
            <Badge tone={check.done ? "good" : "neutral"}>{check.done ? "Done" : "Open"}</Badge> {check.label}
          </p>
          {check.done ? (
            <p className="mt-1 text-xs text-muted">
              {check.checked_by}, {check.checked_at ? formatDate(check.checked_at) : ""}: {check.note}
            </p>
          ) : null}
        </div>
        {check.done ? (
          <Button size="sm" variant="ghost" onClick={() => set.mutate(false)}>
            Withdraw
          </Button>
        ) : null}
      </div>
      {!check.done ? (
        <div className="mt-2 flex flex-wrap gap-2">
          <Input aria-label={`${check.label}: how it was confirmed`} placeholder="How was this confirmed? (reference, document, adviser)" value={note} onChange={(e) => setNote(e.target.value)} className="min-w-60 flex-1" />
          <Button size="sm" onClick={() => set.mutate(true)}>
            Mark done
          </Button>
        </div>
      ) : null}
      <ErrorNotice error={set.error} className="mt-2" />
    </li>
  );
}

function StatusDialog({ code, to, onClose }: { code: string; to: Status; onClose: () => void }) {
  const { api } = useSession();
  const [reason, setReason] = useState("");
  const act = useAction(
    () => ok(api.PUT("/api/v1/admin/markets/{code}/status", { params: { path: { code } }, body: { status: to, reason: reason.trim() } })),
    { success: (r) => `${r.name}: ${STATUS_TEXT[r.marketplace_status]}.`, onDone: onClose },
  );
  return (
    <Dialog open title={`${STATUS_TEXT[to]}?`} onClose={onClose}>
      <form
        className="grid gap-4"
        onSubmit={(e) => {
          e.preventDefault();
          act.mutate(undefined);
        }}
      >
        <Field label="Reason (kept in the audit log)">
          {(p) => <Textarea {...p} rows={3} required minLength={3} value={reason} onChange={(e) => setReason(e.target.value)} />}
        </Field>
        <ErrorNotice error={act.error} />
        <Button type="submit" disabled={act.isPending}>
          Confirm
        </Button>
      </form>
    </Dialog>
  );
}

function RequirementButton({ code }: { code: string }) {
  const { api } = useSession();
  const [open, setOpen] = useState(false);
  const [f, setF] = useState({ kind: "business_registration" as DocKind, required: true, label: "", help: "" });
  const add = useAction(
    () =>
      ok(
        api.POST("/api/v1/admin/markets/{code}/requirements", {
          params: { path: { code } },
          body: { kind: f.kind, required: f.required, label: f.label.trim(), help: f.help.trim() || null },
        }),
      ),
    { success: "Document added. Confirm the list when it is complete.", onDone: () => setOpen(false) },
  );
  return (
    <>
      <Button onClick={() => setOpen(true)}>Add document</Button>
      {open ? (
        <Dialog open title="Add a required document" onClose={() => setOpen(false)}>
          <form
            className="grid gap-4"
            onSubmit={(e) => {
              e.preventDefault();
              add.mutate(undefined);
            }}
          >
            <Field label="Kind">
              {(p) => (
                <Select {...p} value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value as DocKind })}>
                  {Object.entries(KINDS).map(([k, v]) => (
                    <option key={k} value={k}>
                      {v}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
            <Field label="What properties see" hint="The document's local name, e.g. 'CIPC registration certificate'">
              {(p) => <Input {...p} required minLength={2} maxLength={160} value={f.label} onChange={(e) => setF({ ...f, label: e.target.value })} />}
            </Field>
            <Field label="Help (optional)">
              {(p) => <Textarea {...p} rows={2} maxLength={400} value={f.help} onChange={(e) => setF({ ...f, help: e.target.value })} />}
            </Field>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={f.required} onChange={(e) => setF({ ...f, required: e.target.checked })} />
              Required
            </label>
            <ErrorNotice error={add.error} />
            <Button type="submit" disabled={add.isPending}>
              Add
            </Button>
          </form>
        </Dialog>
      ) : null}
    </>
  );
}


type ChargeKind = components["schemas"]["ChargeIn"]["kind"];
const CHARGE_KINDS: Record<ChargeKind, string> = {
  percent: "% of accommodation (excl. VAT)",
  per_night: "Per room per night",
  per_person_night: "Per person per night",
  per_stay: "Per stay",
};

/** Levies and accommodation taxes (D103). Drafts never reach a quote; confirmed ones are ended, never deleted. */
function ChargesCard({ code, currency }: { code: string; currency: string }) {
  const { api } = useSession();
  const path = { params: { path: { code } } };
  const charges = useQuery({ queryKey: ["charges", code], queryFn: () => ok(api.GET("/api/v1/admin/markets/{code}/charges", path)) });
  const [open, setOpen] = useState(false);
  const [f, setF] = useState({ code: "", name: "", kind: "percent" as ChargeKind, value: "", vat: false, collected_for: "", starts_on: "", region: "" });
  const [problem, setProblem] = useState<string | null>(null);
  const add = useAction(
    () => {
      const percent = f.kind === "percent";
      const minor = percent ? null : parseAmount(f.value, currency);
      return ok(
        api.POST("/api/v1/admin/markets/{code}/charges", {
          ...path,
          body: {
            code: f.code.trim(),
            name: f.name.trim(),
            kind: f.kind,
            rate_bp: percent ? Math.round(Number(f.value) * 100) : null,
            amount: minor != null ? { amount_minor: minor, currency } : null,
            region_code: f.region.trim() || null,
            vat_applies: f.vat,
            collected_for: f.collected_for.trim() || null,
            starts_on: f.starts_on,
          },
        }),
      );
    },
    { success: "Charge added as a draft. Confirm it to apply it to prices.", onDone: () => setOpen(false) },
  );
  const confirm = useAction(
    (id: string) => ok(api.POST("/api/v1/admin/markets/{code}/charges/{charge_id}/confirm", { params: { path: { code, charge_id: id } } })),
    { success: "Charge confirmed: new quotes include it." },
  );
  const remove = useAction(
    (id: string) => ok(api.DELETE("/api/v1/admin/markets/{code}/charges/{charge_id}", { params: { path: { code, charge_id: id } } })),
    { success: "Charge removed or ended." },
  );
  const rows = charges.data?.data ?? [];
  return (
    <Card>
      <CardHeader
        title="Levies and accommodation taxes"
        description={`Added to every stay in this country. Fixed amounts are in ${currency}; drafts are never charged.`}
        actions={<Button onClick={() => setOpen(true)}>Add charge</Button>}
      />
      <ErrorNotice error={charges.error ?? confirm.error ?? remove.error} className="mx-5 mt-3" />
      <ul className="divide-y divide-line text-sm">
        {rows.length === 0 ? <li className="px-5 py-4 text-muted">No charges.</li> : null}
        {rows.map((c) => (
          <li key={c.id} className="flex flex-wrap items-center justify-between gap-2 px-5 py-3">
            <div>
              <span className="font-medium">{c.name}</span>{" "}
              <span className="tabular-nums">{c.rate_bp != null ? `${c.rate_bp / 100}%` : c.amount ? formatMoney(c.amount) : ""}</span>{" "}
              {c.draft ? <Badge tone="warn">Draft</Badge> : <Badge tone="good">Applied</Badge>}
              <div className="text-xs text-muted">
                {CHARGE_KINDS[c.kind as ChargeKind] ?? c.kind} · from {c.starts_on}
                {c.ends_on ? ` to ${c.ends_on}` : ""}
                {c.region_code ? ` · region ${c.region_code}` : ""}
                {c.collected_for ? ` · for ${c.collected_for}` : ""}
                {c.vat_applies ? " · VAT added" : ""}
              </div>
            </div>
            <div className="flex gap-1">
              {c.draft ? (
                <Button size="sm" onClick={() => confirm.mutate(c.id)}>
                  Confirm
                </Button>
              ) : null}
              {!c.ends_on ? (
                <Button size="sm" variant="ghost" onClick={() => remove.mutate(c.id)}>
                  {c.draft ? "Delete" : "End"}
                </Button>
              ) : null}
            </div>
          </li>
        ))}
      </ul>
      {open ? (
        <Dialog open title="Add a levy or tax" onClose={() => setOpen(false)}>
          <form
            className="grid gap-4"
            onSubmit={(e) => {
              e.preventDefault();
              if (f.kind !== "percent" && parseAmount(f.value, currency) == null) {
                setProblem(`Enter the amount in ${currency}.`);
                return;
              }
              setProblem(null);
              add.mutate(undefined);
            }}
          >
            <Field label="Code" hint="Lower case, e.g. zw_tourism_levy">
              {(p) => <Input {...p} required pattern="[a-z0-9_]{2,40}" value={f.code} onChange={(e) => setF({ ...f, code: e.target.value })} />}
            </Field>
            <Field label="Name shown to guests">{(p) => <Input {...p} required maxLength={80} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />}</Field>
            <Field label="How it is charged">
              {(p) => (
                <Select {...p} value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value as ChargeKind })}>
                  {Object.entries(CHARGE_KINDS).map(([k, v]) => (
                    <option key={k} value={k}>
                      {v}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
            <Field label={f.kind === "percent" ? "Rate in %" : `Amount (${currency})`}>
              {(p) => <Input {...p} required inputMode="decimal" value={f.value} onChange={(e) => setF({ ...f, value: e.target.value })} />}
            </Field>
            <Field label="Applies from">{(p) => <Input {...p} type="date" required value={f.starts_on} onChange={(e) => setF({ ...f, starts_on: e.target.value })} />}</Field>
            <Field label="Region code (optional)" hint="Only properties in this province or state">
              {(p) => <Input {...p} maxLength={10} value={f.region} onChange={(e) => setF({ ...f, region: e.target.value })} />}
            </Field>
            <Field label="Collected for (optional)">{(p) => <Input {...p} maxLength={120} value={f.collected_for} onChange={(e) => setF({ ...f, collected_for: e.target.value })} />}</Field>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={f.vat} onChange={(e) => setF({ ...f, vat: e.target.checked })} />
              VAT is added to this charge
            </label>
            {problem ? <p className="text-sm text-crit">{problem}</p> : null}
            <ErrorNotice error={add.error} />
            <Button type="submit" disabled={add.isPending}>
              Add as draft
            </Button>
          </form>
        </Dialog>
      ) : null}
    </Card>
  );
}
