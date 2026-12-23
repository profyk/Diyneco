"use client";

import { ok } from "@diyneco/api-client";
import { ErrorNotice, Skeleton, TipRules } from "@diyneco/shared-ui";
import { useQuery, useQueryClient } from "@tanstack/react-query";

import { useSession } from "../session";

/** What is added for the staff and where guests are asked for a tip (D119). */
export function TipSettings() {
  const { api, can } = useSession();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["gratuities"], queryFn: () => ok(api.GET("/api/v1/gratuities")) });
  if (!q.data) return q.error ? <ErrorNotice error={q.error} /> : <Skeleton className="h-40" />;
  const keep = (data: typeof q.data) => qc.setQueryData(["gratuities"], data);
  return (
    <div className="max-w-3xl">
      <p className="mb-4 text-sm text-muted">
        Guests see the rule before they order, on the room tablet, on their phone and on the bill. A change applies to new orders and bills only.
      </p>
      <TipRules
        rules={q.data.data}
        editable={can("settings.update")}
        onSave={async (area, body) => keep(await ok(api.PUT("/api/v1/gratuities/{area}", { params: { path: { area } }, body })))}
        onReset={async (area) => keep(await ok(api.DELETE("/api/v1/gratuities/{area}", { params: { path: { area } } })))}
      />
    </div>
  );
}
