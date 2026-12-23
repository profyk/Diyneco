"use client";

import { Button, EmptyState, ErrorNotice, PageHeader, Skeleton } from "@diyneco/shared-ui";
import { useState } from "react";

import { useSession } from "../../session";
import { OutletPicker, useOutlets } from "../shared";
import { Bills } from "./Bills";
import { Sales } from "./Sales";
import { Tickets } from "./Tickets";
import { Tills } from "./Tills";
import { Tips } from "./Tips";

type Tab = "bills" | "tickets" | "tills" | "tips" | "sales";

/** Running a restaurant or bar (D117): bills and tabs, the kitchen and bar, tills, tips, sales. */
export function Service() {
  const { can } = useSession();
  const outlets = useOutlets();
  const [outletId, setOutletId] = useState("");
  const [tab, setTab] = useState<Tab>("bills");
  const outlet = outlets.data?.find((o) => o.id === outletId) ?? outlets.data?.[0];
  const tabs: [Tab, string, boolean][] = [
    ["bills", "Bills & tabs", true],
    ["tickets", "Kitchen & bar", can("kitchen.view")],
    ["tills", "Tills & cash-up", true],
    ["tips", "Tips", true],
    ["sales", "Sales", can("service.manage")],
  ];
  return (
    <>
      <PageHeader
        title="Restaurant & bar"
        description="Table bills, bar tabs, payments, cash-up and tips."
        actions={
          <div className="flex flex-wrap gap-2">
            {tabs.filter((t) => t[2]).map(([id, text]) => (
              <Button key={id} variant={tab === id ? "primary" : "secondary"} aria-pressed={tab === id} onClick={() => setTab(id)}>{text}</Button>
            ))}
          </div>
        }
      />
      <ErrorNotice error={outlets.error} />
      {outlets.isLoading ? <Skeleton className="h-64" /> : null}
      {outlets.data && !outlet ? <EmptyState title="No restaurant or bar yet" body="A manager adds one under Reservations, Set-up, with its opening hours and tables." /> : null}
      {outlet ? (
        <div className="grid gap-4">
          <OutletPicker outlets={outlets.data ?? []} value={outlet.id} onChange={setOutletId} />
          {tab === "bills" ? <Bills key={outlet.id} outlet={outlet} /> : null}
          {tab === "tickets" ? <Tickets /> : null}
          {tab === "tills" ? <Tills key={outlet.id} outlet={outlet} /> : null}
          {tab === "tips" ? <Tips key={outlet.id} outlet={outlet} /> : null}
          {tab === "sales" ? <Sales key={outlet.id} outlet={outlet} /> : null}
        </div>
      ) : null}
    </>
  );
}
