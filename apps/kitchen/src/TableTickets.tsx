"use client";

import { type components, elapsed, ok } from "@diyneco/api-client";
import { Badge, Button, cn, ErrorNotice } from "@diyneco/shared-ui";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { cookApi } from "./api";

type Ticket = components["schemas"]["Ticket"];
type Item = Ticket["items"][number];

/** Orders from restaurant tables and bar tabs (D117), next to the room orders. */
export function TableTickets({ tickets, now, needCook }: { tickets: Ticket[]; now: number; needCook: (a: () => void) => void }) {
  const qc = useQueryClient();
  const step = useMutation({
    mutationFn: ({ id, action }: { id: string; action: "ready" | "unready" }) =>
      ok(cookApi.POST("/api/v1/kitchen/tickets/{item_id}/{action}", { params: { path: { item_id: id, action } } })),
    onSettled: () => qc.invalidateQueries({ queryKey: ["board"] }),
  });
  if (!tickets.length) return null;
  const mark = (i: Item) => needCook(() => step.mutate({ id: i.id, action: i.status === "ready" ? "unready" : "ready" }));
  return (
    <section aria-label="Tables and bar" className="shrink-0">
      <h2 className="mb-2 font-display text-lg font-semibold text-ink">Tables and bar <span className="text-muted">({tickets.length})</span></h2>
      <ErrorNotice error={step.error} />
      <div className="flex gap-3 overflow-x-auto pb-2">
        {tickets.map((t) => (
          <article key={`${t.check_id}-${t.sent_at}`} className="w-80 shrink-0 rounded-[var(--radius-card)] border-2 border-line bg-surface p-4">
            <header className="flex items-start justify-between gap-3">
              <div>
                <p className="font-display text-2xl font-semibold text-ink">{t.place}</p>
                <p className="text-sm text-muted">{t.outlet} · #{t.number}</p>
              </div>
              <Badge tone="info" className="text-sm">{elapsed(t.sent_at, now)}</Badge>
            </header>
            <ul className="mt-3 flex flex-col gap-2">
              {t.items.map((i) => (
                <li key={i.id} className={cn("flex items-center gap-3 rounded-lg px-2 py-1.5", i.status === "ready" && "bg-good-bg")}>
                  <span className="font-display text-2xl font-semibold tabular-nums text-ink">{i.quantity}×</span>
                  <div className="min-w-0 flex-1">
                    <p className={cn("text-lg font-medium text-ink", i.status === "ready" && "line-through decoration-2")}>{i.name}</p>
                    <p className="text-base text-ink">{i.modifiers.map((m) => String(m.name)).join(", ")}</p>
                    {i.course > 1 ? <p className="text-sm text-muted">Course {i.course}</p> : null}
                    {i.note ? <p className="mt-1 rounded bg-warn-bg px-2 py-1 text-base font-semibold text-warn">{i.note}</p> : null}
                  </div>
                  <Button size="lg" variant={i.status === "ready" ? "secondary" : "success"} disabled={step.isPending} onClick={() => mark(i)}>{i.status === "ready" ? "Undo" : "Ready"}</Button>
                </li>
              ))}
            </ul>
          </article>
        ))}
      </div>
    </section>
  );
}
