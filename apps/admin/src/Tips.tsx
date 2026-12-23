"use client";

import { ok } from "@diyneco/api-client";
import { ErrorNotice, PageHeader, Skeleton, TipRules } from "@diyneco/shared-ui";
import { useQuery, useQueryClient } from "@tanstack/react-query";

import { useSession } from "./session";

/** Diyneco's default service and tip rules (D119). A property's own rule wins over these. */
export function Tips() {
  const { api, can } = useSession();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["admin-gratuities"], queryFn: () => ok(api.GET("/api/v1/admin/gratuities")) });
  return (
    <>
      <PageHeader title="Service & tips" description="The rule for every property that has not set its own. Changes apply to new orders and bills; what is already on a bill stays." />
      <ErrorNotice error={q.error} />
      {q.isLoading ? <Skeleton className="h-40" /> : null}
      {q.data ? (
        <div className="max-w-3xl">
          <TipRules
            defaults
            rules={q.data.data}
            editable={can("platform.billing.manage")}
            onSave={async (area, body) => qc.setQueryData(["admin-gratuities"], await ok(api.PUT("/api/v1/admin/gratuities/{area}", { params: { path: { area } }, body })))}
          />
        </div>
      ) : null}
    </>
  );
}
