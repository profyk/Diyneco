"use client";

import { formatDate, formatTime, ok } from "@diyneco/api-client";
import { Badge, Button, Card, EmptyState, ErrorNotice, Field, PageHeader, Select, Skeleton, Table, Td, Th } from "@diyneco/shared-ui";
import { useInfiniteQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";

import { label } from "./common";
import { useSession } from "./session";

// What Diyneco staff did (D127): who, what, to which hotel and why. Read only; nothing here can
// be edited or removed.

const AREAS = [
  ["", "Everything"],
  ["platform.staff", "Staff and roles"],
  ["platform.", "All platform changes"],
  ["hotel.", "Hotels"],
  ["plan.", "Plans"],
  ["site.", "Website"],
  ["legal.", "Legal documents"],
  ["flag.", "Feature flags"],
  ["auth.", "Sign-in and security"],
] as const;

/** "platform.staff_roles_changed" reads "Staff roles changed". */
function sentence(action: string): string {
  return label(action.replace(/^platform\./, "").replace(/\./g, " "));
}

export function Audit() {
  const { api } = useSession();
  const [area, setArea] = useState("");
  const [who, setWho] = useState<{ id: string; name: string } | null>(null);
  const [open, setOpen] = useState<number | null>(null);
  const q = useInfiniteQuery({
    queryKey: ["staff-audit", area, who?.id],
    initialPageParam: undefined as number | undefined,
    queryFn: ({ pageParam }) =>
      ok(api.GET("/api/v1/admin/audit", { params: { query: { action: area || undefined, actor_id: who?.id, before: pageParam, limit: 50 } } })),
    getNextPageParam: (last) => (last.next_cursor ? Number(last.next_cursor) : undefined),
  });
  const rows = q.data?.pages.flatMap((p) => p.data) ?? [];
  return (
    <>
      <PageHeader title="Audit trail" description="Everything Diyneco staff did, newest first. It cannot be changed or deleted." />
      <div className="mb-4 flex flex-wrap items-end gap-3">
        <Field label="Area">
          {(p) => (
            <Select {...p} value={area} onChange={(e) => setArea(e.target.value)}>
              {AREAS.map(([k, t]) => (
                <option key={k} value={k}>
                  {t}
                </option>
              ))}
            </Select>
          )}
        </Field>
        {who ? (
          <Button variant="secondary" onClick={() => setWho(null)}>
            Only {who.name} · show everyone
          </Button>
        ) : null}
      </div>
      <ErrorNotice error={q.error} className="mb-4" />
      <Card>
        {q.isLoading ? (
          <Skeleton className="m-5 h-60" />
        ) : rows.length ? (
          <Table>
            <thead>
              <tr>
                <Th>When</Th>
                <Th>Who</Th>
                <Th>What</Th>
                <Th>Hotel</Th>
                <Th>Reason</Th>
                <Th />
              </tr>
            </thead>
            <tbody>
              {rows.map((e) => (
                <tr key={e.id} className="align-top">
                  <Td className="whitespace-nowrap tabular-nums text-muted">
                    {formatDate(e.created_at)} {formatTime(e.created_at)}
                  </Td>
                  <Td>
                    {e.actor_id ? (
                      <button type="button" className="text-left font-medium text-blue hover:underline" onClick={() => setWho({ id: e.actor_id ?? "", name: e.actor_label })}>
                        {e.actor_label}
                      </button>
                    ) : (
                      <Badge>{e.actor_label}</Badge>
                    )}
                  </Td>
                  <Td>
                    <span className="font-medium text-ink">{sentence(e.action)}</span>
                    {open === e.id && e.details ? (
                      <pre className="mt-2 max-w-xl overflow-auto whitespace-pre-wrap break-words rounded-lg bg-surface-2 p-3 font-mono text-xs text-ink">{JSON.stringify(e.details, null, 2)}</pre>
                    ) : null}
                  </Td>
                  <Td>
                    {e.hotel_id ? (
                      <Link className="text-blue hover:underline" href={`/hotels/${e.hotel_id}`}>
                        {e.hotel_name ?? "A hotel"}
                      </Link>
                    ) : (
                      <span className="text-muted">–</span>
                    )}
                  </Td>
                  <Td className="max-w-xs text-muted">{e.reason ?? "–"}</Td>
                  <Td className="text-right">
                    {e.details && Object.keys(e.details).length ? (
                      <Button size="sm" variant="ghost" aria-expanded={open === e.id} onClick={() => setOpen(open === e.id ? null : e.id)}>
                        {open === e.id ? "Hide" : "Details"}
                      </Button>
                    ) : null}
                  </Td>
                </tr>
              ))}
            </tbody>
          </Table>
        ) : (
          <EmptyState title="Nothing here" body={area || who ? "No actions match this filter." : "Actions appear here as staff work."} />
        )}
      </Card>
      {q.hasNextPage ? (
        <div className="mt-4 text-center">
          <Button variant="secondary" loading={q.isFetchingNextPage} onClick={() => void q.fetchNextPage()}>
            Show older
          </Button>
        </div>
      ) : null}
    </>
  );
}
