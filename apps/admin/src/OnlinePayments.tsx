"use client";

import { type components, formatDate, formatMoney, ok } from "@diyneco/api-client";
import { Badge, Button, Card, CardHeader, Dialog, EmptyState, ErrorNotice, Field, Input, PageHeader, Skeleton, Table, Td, Th } from "@diyneco/shared-ui";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { useSession } from "./session";

type Provider = components["schemas"]["AdminProvider"];

/** Payment providers and the properties connected to them (D121). No guest data and no keys. */
export function OnlinePayments() {
  const { api, can } = useSession();
  const qc = useQueryClient();
  const key = ["admin-online-payments"];
  const q = useQuery({ queryKey: key, queryFn: () => ok(api.GET("/api/v1/admin/online-payments")), refetchInterval: 60_000 });
  const [pausing, setPausing] = useState<Provider | null>(null);
  const [note, setNote] = useState("");
  const change = useMutation({
    mutationFn: ({ name, enabled, text }: { name: string; enabled: boolean; text: string | null }) =>
      ok(api.PUT("/api/v1/admin/online-payments/providers/{name}", { params: { path: { name } }, body: { enabled, note: text } })),
    onSuccess: (data) => {
      qc.setQueryData(key, data);
      setPausing(null);
      setNote("");
    },
  });
  const edit = can("platform.billing.manage");
  return (
    <>
      <PageHeader
        title="Online payments"
        description="Guests pay into each property's own provider account. Diyneco never holds the money and never sees card or bank details."
      />
      <ErrorNotice error={q.error ?? (pausing ? null : change.error)} />
      {q.isLoading ? <Skeleton className="h-40" /> : null}
      {q.data ? (
        <div className="grid gap-6">
          <div className="grid gap-4 md:grid-cols-2">
            {q.data.providers.map((p) => (
              <Card key={p.name}>
                <CardHeader
                  title={p.label}
                  description={p.description}
                  actions={p.enabled ? <Badge tone="good">On</Badge> : <Badge tone="warn">Paused</Badge>}
                />
                <div className="grid gap-3 px-5 pb-5 text-sm text-muted">
                  <p>
                    {p.countries.length ? `${p.countries.join(", ")} · ${p.currencies.join(", ")}` : "Every country"} · {p.connections} connected
                  </p>
                  {p.note ? <p className="text-warn">{p.note}</p> : null}
                  {edit ? (
                    <div>
                      {p.enabled ? (
                        <Button size="sm" variant="secondary" onClick={() => setPausing(p)}>
                          Pause for everyone
                        </Button>
                      ) : (
                        <Button size="sm" loading={change.isPending} onClick={() => change.mutate({ name: p.name, enabled: true, text: null })}>
                          Switch back on
                        </Button>
                      )}
                    </div>
                  ) : null}
                </div>
              </Card>
            ))}
          </div>
          <Card>
            <CardHeader title="Connected properties" description="Totals are for the last 30 days, tips included." />
            {q.data.connections.length ? (
              <Table>
                <thead>
                  <tr>
                    <Th>Property</Th>
                    <Th>Provider</Th>
                    <Th>Connected</Th>
                    <Th className="text-right">Payments</Th>
                    <Th className="text-right">Total</Th>
                    <Th>Health</Th>
                  </tr>
                </thead>
                <tbody>
                  {q.data.connections.map((c) => (
                    <tr key={c.property_id}>
                      <Td>
                        {c.property} <span className="text-muted">({c.country})</span>
                      </Td>
                      <Td>
                        {q.data.providers.find((p) => p.name === c.provider)?.label ?? c.provider} {c.test_mode ? <Badge tone="warn">Test</Badge> : null}
                      </Td>
                      <Td className="text-muted">{formatDate(c.connected_at)}</Td>
                      <Td className="text-right tabular-nums">{c.paid_count}</Td>
                      <Td className="text-right tabular-nums">{formatMoney(c.paid)}</Td>
                      <Td className="max-w-72">
                        <span className="flex flex-wrap gap-1">
                          {c.refunds_failed ? <Badge tone="crit">{c.refunds_failed} failed refund{c.refunds_failed === 1 ? "" : "s"}</Badge> : null}
                          {c.waiting ? <Badge tone="info">{c.waiting} waiting</Badge> : null}
                          {!c.refunds_failed && !c.last_problem ? <Badge tone="good">Working</Badge> : null}
                        </span>
                        {c.last_problem ? <span className="mt-1 block text-xs text-crit">{c.last_problem}</span> : null}
                      </Td>
                    </tr>
                  ))}
                </tbody>
              </Table>
            ) : (
              <EmptyState title="No property has connected an account yet" />
            )}
          </Card>
        </div>
      ) : null}
      <Dialog
        open={pausing !== null}
        onClose={() => setPausing(null)}
        title={`Pause ${pausing?.label ?? ""} for every property?`}
        description="Guests can start no new payments with it. Payments already under way still settle, and refunds still go out."
        footer={
          <>
            <Button variant="secondary" onClick={() => setPausing(null)}>
              Cancel
            </Button>
            <Button loading={change.isPending} onClick={() => pausing && change.mutate({ name: pausing.name, enabled: false, text: note.trim() || null })}>
              Pause
            </Button>
          </>
        }
      >
        <div className="grid gap-4">
          <Field label="Message for the properties (optional)">
            {(f) => <Input {...f} maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} />}
          </Field>
          <ErrorNotice error={change.error} />
        </div>
      </Dialog>
    </>
  );
}
