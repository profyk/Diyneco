"use client";

import { elapsed, ok } from "@diyneco/api-client";
import { Badge, Button, EmptyState, ErrorNotice, Skeleton } from "@diyneco/shared-ui";
import { useQuery } from "@tanstack/react-query";

import { useAction } from "../../common";
import { useSession } from "../../session";

/** What the kitchen and bar still have to make for tables and tabs. No prices here. */
export function Tickets() {
  const { api, can } = useSession();
  const q = useQuery({ queryKey: ["tickets"], refetchInterval: 10_000, queryFn: () => ok(api.GET("/api/v1/kitchen/tickets")) });
  const step = useAction(({ id, action }: { id: string; action: "start" | "ready" | "unready" }) =>
    ok(api.POST("/api/v1/kitchen/tickets/{item_id}/{action}", { params: { path: { item_id: id, action } } })),
  );
  const rows = q.data?.data ?? [];
  return (
    <section className="grid gap-4">
      <ErrorNotice error={q.error ?? step.error} />
      {q.isLoading ? <Skeleton className="h-40" /> : null}
      {q.data && !rows.length ? <EmptyState title="Nothing to make" body="Orders sent from tables and tabs appear here." /> : null}
      <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
        {rows.map((t) => (
          <li key={`${t.check_id}-${t.sent_at}`} className="rounded-card border border-line bg-surface p-4">
            <div className="flex items-center justify-between gap-2">
              <h3 className="font-display text-lg font-semibold">{t.place}</h3>
              <Badge tone="info">{elapsed(t.sent_at)}</Badge>
            </div>
            <p className="text-sm text-muted">{t.outlet} · #{t.number} · {t.covers} {t.covers === 1 ? "guest" : "guests"}</p>
            <ul className="mt-3 grid gap-2">
              {t.items.map((i) => (
                <li key={i.id} className="flex items-center gap-2 text-sm">
                  <span className="flex-1">
                    <strong>{i.quantity}×</strong> {i.name}
                    <span className="block text-xs text-muted">{[i.station.name, i.course > 1 ? `course ${i.course}` : "", ...i.modifiers.map((m) => String(m.name)), i.note ?? ""].filter(Boolean).join(" · ")}</span>
                  </span>
                  {!can("kitchen.update") ? (
                    <Badge tone={i.status === "ready" ? "good" : "neutral"}>{i.status}</Badge>
                  ) : i.status === "ready" ? (
                    <Button variant="ghost" disabled={step.isPending} onClick={() => step.mutate({ id: i.id, action: "unready" })}>Undo ready</Button>
                  ) : (
                    <Button variant="success" disabled={step.isPending} aria-label={`${i.name} ready`} onClick={() => step.mutate({ id: i.id, action: "ready" })}>Ready</Button>
                  )}
                </li>
              ))}
            </ul>
          </li>
        ))}
      </ul>
    </section>
  );
}
