"use client";

import { cn, PageHeader } from "@diyneco/shared-ui";
import { useEffect, useState } from "react";

import { OnlinePayments } from "../payments/OnlinePayments";
import { RecordedPayments } from "./Lists";

const TABS = { recorded: "Taken by staff", online: "Paid online" } as const;
type Tab = keyof typeof TABS;

export function Payments() {
  const [tab, setTab] = useState<Tab>("recorded");
  useEffect(() => {
    if (new URLSearchParams(window.location.search).get("tab") === "online") setTab("online");
  }, []);
  return (
    <>
      <PageHeader title="Payments" description="Payments and tips. Tips are never hotel revenue." />
      <div role="tablist" className="mb-5 flex flex-wrap gap-1">
        {(Object.keys(TABS) as Tab[]).map((k) => (
          <button
            key={k}
            role="tab"
            aria-selected={tab === k}
            onClick={() => setTab(k)}
            className={cn("rounded-full px-3 py-1.5 text-sm font-medium", tab === k ? "bg-brand text-on-brand" : "bg-surface text-ink hover:bg-surface-2")}
          >
            {TABS[k]}
          </button>
        ))}
      </div>
      {tab === "online" ? <OnlinePayments /> : <RecordedPayments />}
    </>
  );
}
