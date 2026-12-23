"use client";

import { type components, formatDate, formatMoney, formatTime, ok } from "@diyneco/api-client";
import { Badge, Button, Card, Dialog, EmptyState, ErrorNotice, Field, PageHeader, Select, Skeleton, StatTile, Table, Td, Th } from "@diyneco/shared-ui";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { useSession } from "../../session";
import { quantity } from "../shared";
import { CountDialog, ItemDialog, ReceiveDialog, WasteDialog } from "./StockForms";
import { Recipes } from "./Recipes";
import { Suppliers } from "./Suppliers";

export type StockItem = components["schemas"]["StockItemOut"];
export const AREAS: Record<StockItem["area"], string> = { kitchen: "Kitchen", bar: "Bar", store: "Store room" };
const MOVES: Record<string, string> = { received: "Delivery", sold: "Sold", returned: "Put back", wasted: "Written off", counted: "Counted" };

/** Back-of-house stock (D117): what is on the shelf, what to order, deliveries, counts, recipes. */
export function Stock() {
  const { api, can } = useSession();
  const manage = can("stock.manage");
  const [tab, setTab] = useState<"stock" | "recipes" | "suppliers">("stock");
  const [area, setArea] = useState("");
  const [lowOnly, setLowOnly] = useState(false);
  const [doing, setDoing] = useState<"receive" | "count" | "new" | null>(null);
  const [item, setItem] = useState<StockItem | null>(null);
  const q = useQuery({ queryKey: ["stock"], queryFn: () => ok(api.GET("/api/v1/stock/items")) });
  const all = q.data?.data ?? [];
  const rows = all.filter((i) => (!area || i.area === area) && (!lowOnly || i.low));
  return (
    <>
      <PageHeader
        title="Stock"
        description="Kitchen, bar and store room. Selling a dish or drink takes its recipe out of stock."
        actions={
          <div className="flex gap-2">
            {(["stock", "recipes", "suppliers"] as const).map((t) => (
              <Button key={t} variant={tab === t ? "primary" : "secondary"} aria-pressed={tab === t} onClick={() => setTab(t)}>{t[0]!.toUpperCase() + t.slice(1)}</Button>
            ))}
          </div>
        }
      />
      <ErrorNotice error={q.error} />
      {q.isLoading ? <Skeleton className="h-64" /> : null}
      {tab === "recipes" ? <Recipes items={all} manage={manage} /> : null}
      {tab === "suppliers" ? <Suppliers manage={manage} /> : null}
      {tab === "stock" && q.data ? (
        <section className="grid gap-4">
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-3">
            <StatTile label="Items" value={String(all.length)} />
            <StatTile label="Low or out" value={String(q.data.low)} />
            <StatTile label="Stock value" value={formatMoney(q.data.value)} />
          </div>
          <div className="flex flex-wrap items-end gap-2">
            <Field label="Area">
              {(p) => (
                <Select {...p} value={area} onChange={(e) => setArea(e.target.value)}>
                  <option value="">All</option>
                  {Object.entries(AREAS).map(([k, text]) => <option key={k} value={k}>{text}</option>)}
                </Select>
              )}
            </Field>
            <Button variant="secondary" aria-pressed={lowOnly} onClick={() => setLowOnly(!lowOnly)}>{lowOnly ? "Show everything" : "What to order"}</Button>
            {manage ? (
              <div className="ml-auto flex flex-wrap gap-2">
                <Button variant="secondary" onClick={() => setDoing("new")}>Add item</Button>
                <Button variant="secondary" disabled={!rows.length} onClick={() => setDoing("count")}>Stock count</Button>
                <Button disabled={!all.length} onClick={() => setDoing("receive")}>Receive delivery</Button>
              </div>
            ) : null}
          </div>
          {!rows.length ? <EmptyState title={all.length ? "Nothing here" : "No stock items yet"} body={all.length ? "Change the filter to see more." : "Add what you keep in the kitchen, bar and store room, then record a delivery."} /> : null}
          {rows.length ? (
            <Card>
              <Table>
                <thead>
                  <tr><Th>Item</Th><Th>Area</Th><Th className="text-right">In stock</Th><Th className="text-right">Order</Th><Th className="text-right">Unit cost</Th><Th className="text-right">Value</Th><Th /></tr>
                </thead>
                <tbody>
                  {rows.map((i) => (
                    <tr key={i.id}>
                      <Td>{i.name}{i.supplier ? <span className="block text-xs text-muted">{i.supplier.name}</span> : null}</Td>
                      <Td>{AREAS[i.area]}</Td>
                      <Td className="text-right tabular-nums">{quantity(i.on_hand_milli)} {i.unit} {i.low ? <Badge tone={i.on_hand_milli <= 0 ? "crit" : "warn"}>{i.on_hand_milli < 0 ? "count this" : i.on_hand_milli === 0 ? "out" : "low"}</Badge> : null}</Td>
                      <Td className="text-right tabular-nums">{i.to_order_milli ? `${quantity(i.to_order_milli)} ${i.unit}` : ""}</Td>
                      <Td className="text-right tabular-nums">{formatMoney(i.unit_cost)}</Td>
                      <Td className="text-right tabular-nums">{formatMoney(i.value)}</Td>
                      <Td className="text-right"><Button variant="ghost" aria-label={`Open ${i.name}`} onClick={() => setItem(i)}>Open</Button></Td>
                    </tr>
                  ))}
                </tbody>
              </Table>
            </Card>
          ) : null}
        </section>
      ) : null}
      {doing === "new" ? <ItemDialog onClose={() => setDoing(null)} /> : null}
      {doing === "receive" ? <ReceiveDialog items={all} onClose={() => setDoing(null)} /> : null}
      {doing === "count" ? <CountDialog items={rows} onClose={() => setDoing(null)} /> : null}
      {item ? <ItemHistory item={item} manage={manage} onClose={() => setItem(null)} /> : null}
    </>
  );
}

function ItemHistory({ item, manage, onClose }: { item: StockItem; manage: boolean; onClose: () => void }) {
  const { api } = useSession();
  const [doing, setDoing] = useState<"edit" | "waste" | null>(null);
  const q = useQuery({
    queryKey: ["stock-moves", item.id],
    queryFn: () => ok(api.GET("/api/v1/stock/items/{item_id}/movements", { params: { path: { item_id: item.id } } })),
  });
  if (doing === "edit") return <ItemDialog item={item} onClose={onClose} />;
  if (doing === "waste") return <WasteDialog item={item} onClose={onClose} />;
  return (
    <Dialog
      open
      onClose={onClose}
      title={item.name}
      description={`${quantity(item.on_hand_milli)} ${item.unit} in stock`}
      footer={
        manage ? (
          <>
            <Button variant="secondary" onClick={() => setDoing("edit")}>Edit</Button>
            <Button onClick={() => setDoing("waste")}>Write off</Button>
          </>
        ) : undefined
      }
    >
      <ErrorNotice error={q.error} />
      {q.isLoading ? <Skeleton className="h-24" /> : null}
      {q.data && !q.data.data.length ? <p className="text-sm text-muted">Nothing has moved yet.</p> : null}
      <ul className="grid gap-1 text-sm">
        {q.data?.data.map((m) => (
          <li key={m.id} className="flex flex-wrap justify-between gap-2">
            <span>{formatDate(m.at)} {formatTime(m.at)} · {MOVES[m.kind]}{[m.reference, m.reason].filter(Boolean).map((x) => ` · ${x}`).join("")}</span>
            <span className="tabular-nums">{m.quantity_milli > 0 ? "+" : ""}{quantity(m.quantity_milli)} → {quantity(m.balance_milli)}</span>
          </li>
        ))}
      </ul>
    </Dialog>
  );
}
