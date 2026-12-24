"use client";

import { type components, formatDate, formatTime, ok } from "@diyneco/api-client";
import { Badge, Button, Card, CardHeader, Dialog, ErrorNotice, Field, Input, PasswordInput, Select, Skeleton } from "@diyneco/shared-ui";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { useAction } from "../common";
import { useSession } from "../session";

type Setup = components["schemas"]["OnlinePaymentSetup"];
type Provider = components["schemas"]["ProviderOut"];
type Connection = components["schemas"]["ConnectionOut"];
type Uses = Pick<Connection, "methods" | "for_stays" | "for_restaurant" | "for_bookings">;

const USES = [
  ["for_stays", "Hotel bills", "Guests pay their room's bill from “My stay”."],
  ["for_restaurant", "Restaurant bills", "Guests pay at the table, and can split the bill."],
  ["for_bookings", "New bookings", "Travellers pay when they book on Diyneco."],
] as const;

/** Connecting the property's own payment account (D121). The provider's plug-in says which
 * fields and steps to show, so a new provider needs no new screen. */
export function OnlinePaymentSetup() {
  const { api } = useSession();
  const q = useQuery({ queryKey: ["online-payment-setup"], queryFn: () => ok(api.GET("/api/v1/online-payments/setup")) });
  const [open, setOpen] = useState<Provider | null>(null);
  if (!q.data) return q.error ? <ErrorNotice error={q.error} /> : <Skeleton className="h-40" />;
  const { connection, providers } = q.data;
  return (
    <div className="flex max-w-3xl flex-col gap-6">
      <p className="text-sm text-muted">
        Guests pay their bill from their own phone. The money goes straight into your account at the payment provider: Diyneco never holds it. Card and bank
        details are typed on the provider&apos;s page only, so neither you nor Diyneco ever sees them.
      </p>
      {connection ? (
        <Connected key={connection.id + connection.methods.join()} connection={connection} provider={providers.find((p) => p.name === connection.provider)} onKeys={setOpen} />
      ) : (
        providers.map((p) => (
          <Card key={p.name}>
            <CardHeader
              title={p.label}
              description={p.description}
              actions={
                <Button size="sm" disabled={!p.available} onClick={() => setOpen(p)}>
                  Connect
                </Button>
              }
            />
            <div className="px-5 pb-5 text-sm text-muted">
              <p>{p.methods.map((m) => m.label).join(" · ")}</p>
              {p.note ? <p className="mt-2 text-warn">{p.note}</p> : !p.available ? <p className="mt-2">Not available in your country or currency yet.</p> : null}
            </div>
          </Card>
        ))
      )}
      {open ? <ConnectDialog provider={open} setup={q.data} onClose={() => setOpen(null)} /> : null}
    </div>
  );
}

function UsesFields({ provider, value, onChange }: { provider: Provider; value: Uses; onChange: (v: Uses) => void }) {
  return (
    <div className="grid gap-5 sm:grid-cols-2">
      <fieldset className="grid content-start gap-3">
        <legend className="mb-2 text-sm font-semibold">Guests can pay for</legend>
        {USES.map(([key, title, help]) => (
          <label key={key} className="flex items-start gap-3 text-sm">
            <input type="checkbox" className="mt-1 size-4" checked={value[key]} onChange={(e) => onChange({ ...value, [key]: e.target.checked })} />
            <span>
              {title}
              <span className="block text-muted">{help}</span>
            </span>
          </label>
        ))}
      </fieldset>
      <fieldset className="grid content-start gap-3">
        <legend className="mb-2 text-sm font-semibold">Ways to pay</legend>
        {provider.methods.map((m) => (
          <label key={m.key} className="flex items-start gap-3 text-sm">
            <input
              type="checkbox"
              className="mt-1 size-4"
              checked={value.methods.includes(m.key)}
              onChange={(e) => onChange({ ...value, methods: e.target.checked ? [...value.methods, m.key] : value.methods.filter((x) => x !== m.key) })}
            />
            <span>
              {m.label}
              <span className="block text-muted">{m.help}</span>
            </span>
          </label>
        ))}
      </fieldset>
    </div>
  );
}

function CopyRow({ label, value }: { label: string; value: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line bg-surface-2 px-3 py-2">
      <div className="min-w-0">
        <p className="text-xs text-muted">{label}</p>
        <p className="break-all font-mono text-xs text-ink">{value}</p>
      </div>
      <Button
        size="sm"
        variant="ghost"
        onClick={async () => {
          await navigator.clipboard.writeText(value);
          setCopied(true);
          setTimeout(() => setCopied(false), 2000);
        }}
      >
        {copied ? "Copied" : "Copy"}
      </Button>
    </div>
  );
}

function Connected({ connection: c, provider, onKeys }: { connection: Connection; provider?: Provider; onKeys: (p: Provider) => void }) {
  const { api } = useSession();
  const [uses, setUses] = useState<Uses>(c);
  const [leaving, setLeaving] = useState(false);
  const save = useAction((body: Uses) => ok(api.PATCH("/api/v1/online-payments/setup", { body })), { success: "Saved." });
  const check = useAction(() => ok(api.POST("/api/v1/online-payments/setup/check")), {
    success: (r) => (r.connection?.last_problem ? "The provider reported a problem." : "The connection works."),
  });
  const leave = useAction(() => ok(api.DELETE("/api/v1/online-payments/setup")), { success: "Disconnected. The keys are erased.", onDone: () => setLeaving(false) });
  const pick = ({ methods, for_stays, for_restaurant, for_bookings }: Uses): Uses => ({ methods, for_stays, for_restaurant, for_bookings });
  const changed = JSON.stringify(pick(uses)) !== JSON.stringify(pick(c));
  return (
    <Card>
      <CardHeader
        title={c.label}
        description={`Connected ${formatDate(c.connected_at)}${c.checked_at ? ` · checked ${formatDate(c.checked_at)} ${formatTime(c.checked_at)}` : ""}`}
        actions={
          <div className="flex flex-wrap gap-2">
            {c.test_mode ? <Badge tone="warn">Test account</Badge> : <Badge tone="good">Live</Badge>}
            {!c.taking_payments ? <Badge tone="crit">Not taking payments</Badge> : null}
          </div>
        }
      />
      <div className="grid gap-5 px-5 pb-5">
        {!c.taking_payments ? (
          <p className="rounded-xl bg-warn-bg px-4 py-3 text-sm text-warn">
            Test accounts move no money, so guests cannot use this one here. Disconnect it and connect your live account.
          </p>
        ) : null}
        {provider?.note ? <p className="rounded-xl bg-warn-bg px-4 py-3 text-sm text-warn">{provider.note}</p> : null}
        {c.last_problem ? <p role="alert" className="rounded-xl bg-crit-bg px-4 py-3 text-sm text-crit">Last problem: {c.last_problem}</p> : null}
        {provider ? <UsesFields provider={provider} value={uses} onChange={setUses} /> : null}
        {c.webhook_url ? <CopyRow label={`Webhook address for ${c.label} (optional)`} value={c.webhook_url} /> : null}
        <ErrorNotice error={save.error ?? check.error} />
        <div className="flex flex-wrap gap-2">
          <Button disabled={!changed || !uses.methods.length} loading={save.isPending} onClick={() => save.mutate(pick(uses))}>
            Save changes
          </Button>
          <Button variant="secondary" loading={check.isPending} onClick={() => check.mutate(undefined)}>
            Check connection
          </Button>
          {provider?.fields.length ? (
            <Button variant="secondary" onClick={() => onKeys(provider)}>
              Change keys
            </Button>
          ) : null}
          <Button variant="ghost" onClick={() => setLeaving(true)}>
            Disconnect
          </Button>
        </div>
      </div>
      <Dialog
        open={leaving}
        onClose={() => setLeaving(false)}
        title={`Disconnect ${c.label}?`}
        description="Guests can no longer pay online, and the keys are erased. Past payments stay in your lists. Refunds for them must then be made at the provider."
        footer={
          <>
            <Button variant="secondary" onClick={() => setLeaving(false)}>
              Keep it
            </Button>
            <Button loading={leave.isPending} onClick={() => leave.mutate(undefined)}>
              Disconnect
            </Button>
          </>
        }
      >
        <ErrorNotice error={leave.error} />
      </Dialog>
    </Card>
  );
}

function ConnectDialog({ provider, setup, onClose }: { provider: Provider; setup: Setup; onClose: () => void }) {
  const { api } = useSession();
  const now = setup.connection?.provider === provider.name ? setup.connection : null;
  const [values, setValues] = useState<Record<string, string>>(() =>
    Object.fromEntries(provider.fields.filter((f) => !f.secret).map((f) => [f.key, String(now?.credentials[f.key] ?? "")])),
  );
  const [uses, setUses] = useState<Uses>(now ?? { methods: provider.methods.slice(0, 1).map((m) => m.key), for_stays: true, for_restaurant: true, for_bookings: true });
  const connect = useAction(
    () =>
      ok(
        api.PUT("/api/v1/online-payments/setup", {
          body: {
            provider: provider.name,
            test_mode: now?.test_mode ?? provider.sandbox,
            credentials: values,
            methods: uses.methods,
            for_stays: uses.for_stays,
            for_restaurant: uses.for_restaurant,
            for_bookings: uses.for_bookings,
          },
        }),
      ),
    { success: `${provider.label} is connected.`, onDone: onClose },
  );
  const missing = provider.fields.some((f) => f.required && !values[f.key]?.trim() && !(f.secret && now?.credentials[f.key]));
  return (
    <Dialog
      open
      onClose={onClose}
      title={now ? `Change your ${provider.label} keys` : `Connect ${provider.label}`}
      description="We check the keys with the provider before saving them. They are stored encrypted."
      size="lg"
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button loading={connect.isPending} disabled={missing || !uses.methods.length} onClick={() => connect.mutate(undefined)}>
            {now ? "Check and save" : "Check and connect"}
          </Button>
        </>
      }
    >
      <div className="grid gap-5">
        {provider.sandbox ? <p className="rounded-xl bg-warn-bg px-4 py-3 text-sm text-warn">For trying things out. No money moves.</p> : null}
        {provider.steps.length && !now ? (
          <ol className="grid list-decimal gap-2 pl-5 text-sm text-muted">
            {provider.steps.map((s) => (
              <li key={s}>{s}</li>
            ))}
          </ol>
        ) : null}
        {provider.fields.length ? (
          <>
            <CopyRow label="Return address: guests come back here after paying" value={setup.return_url} />
            <div className="grid gap-4 sm:grid-cols-2">
              {provider.fields.map((f) => {
                const set = Boolean(f.secret && now?.credentials[f.key]);
                const props = { value: values[f.key] ?? "", onChange: (e: { target: { value: string } }) => setValues((v) => ({ ...v, [f.key]: e.target.value })) };
                return (
                  <Field key={f.key} label={f.required ? f.label : `${f.label} (optional)`} hint={f.help || undefined}>
                    {(ids) =>
                      f.options.length ? (
                      <Select {...ids} {...props}>
                        <option value="">Choose…</option>
                        {f.options.map((o) => (
                          <option key={o.value} value={o.value}>
                            {o.label}
                          </option>
                        ))}
                      </Select>
                    ) : f.secret ? (
                      <PasswordInput {...ids} autoComplete="off" placeholder={set ? "Saved. Leave empty to keep it." : undefined} {...props} />
                    ) : (
                      <Input {...ids} autoComplete="off" spellCheck={false} {...props} />
                      )
                    }
                  </Field>
                );
              })}
            </div>
          </>
        ) : null}
        <UsesFields provider={provider} value={uses} onChange={setUses} />
        <ErrorNotice error={connect.error} />
      </div>
    </Dialog>
  );
}
