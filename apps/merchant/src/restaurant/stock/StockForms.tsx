"use client";

import { type components, ok } from "@diyneco/api-client";
import { Button, Dialog, ErrorNotice, Field, Input, Select } from "@diyneco/shared-ui";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { useAction } from "../../common";
import { useCurrency, useSession } from "../../session";
import { AmountField, minor, quantity, toMilli } from "../shared";
import { AREAS, type StockItem } from "./Stock";

type ItemIn = components["schemas"]["StockItemIn"];
const UNITS: ItemIn["unit"][] = ["each", "kg", "l", "bottle", "case", "portion"];

function useSuppliers() {
  const { api } = useSession();
  return useQuery({ queryKey: ["suppliers"], queryFn: () => ok(api.GET("/api/v1/stock/suppliers")) }).data?.data ?? [];
}

export function ItemDialog({ item, onClose }: { item?: StockItem; onClose: () => void }) {
  const { api } = useSession();
  const suppliers = useSuppliers();
  const [f, setF] = useState({
    name: item?.name ?? "",
    area: item?.area ?? ("kitchen" as ItemIn["area"]),
    unit: item?.unit ?? ("each" as ItemIn["unit"]),
    supplier: item?.supplier?.id ?? "",
    reorder: item ? String(item.reorder_milli / 1000) : "0",
    par: item ? String(item.par_milli / 1000) : "0",
  });
  const [reorder, par] = [toMilli(f.reorder), toMilli(f.par)];
  const body = (): ItemIn => ({ name: f.name.trim(), area: f.area, unit: f.unit, supplier_id: f.supplier || null, reorder_milli: reorder ?? 0, par_milli: par ?? 0 });
  const save = useAction(
    () =>
      item
        ? ok(api.PUT("/api/v1/stock/items/{item_id}", { params: { path: { item_id: item.id } }, body: body() }))
        : ok(api.POST("/api/v1/stock/items", { body: body() })),
    { success: (i) => `${i.name} saved.`, onDone: onClose },
  );
  const remove = useAction(() => ok(api.DELETE("/api/v1/stock/items/{item_id}", { params: { path: { item_id: item?.id ?? "" } } })), { success: "Item removed.", onDone: onClose });
  return (
    <Dialog
      open
      onClose={onClose}
      title={item ? `Edit ${item.name}` : "Add a stock item"}
      footer={
        <>
          {item ? <Button variant="ghost" disabled={remove.isPending} onClick={() => remove.mutate(undefined)}>Remove item</Button> : null}
          <Button disabled={f.name.trim().length < 2 || reorder == null || par == null || save.isPending} onClick={() => save.mutate(undefined)}>Save item</Button>
        </>
      }
    >
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Item name">{(p) => <Input {...p} autoFocus maxLength={120} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />}</Field>
        <Field label="Supplier">
          {(p) => (
            <Select {...p} value={f.supplier} onChange={(e) => setF({ ...f, supplier: e.target.value })}>
              <option value="">None</option>
              {suppliers.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </Select>
          )}
        </Field>
        <Field label="Kept in">
          {(p) => <Select {...p} value={f.area} onChange={(e) => setF({ ...f, area: e.target.value as ItemIn["area"] })}>{Object.entries(AREAS).map(([k, text]) => <option key={k} value={k}>{text}</option>)}</Select>}
        </Field>
        <Field label="Counted in">
          {(p) => <Select {...p} value={f.unit} onChange={(e) => setF({ ...f, unit: e.target.value as ItemIn["unit"] })}>{UNITS.map((u) => <option key={u} value={u}>{u}</option>)}</Select>}
        </Field>
        <Field label="Reorder at" hint="At or below this it shows as low.">{(p) => <Input {...p} inputMode="decimal" value={f.reorder} onChange={(e) => setF({ ...f, reorder: e.target.value })} />}</Field>
        <Field label="Fill up to">{(p) => <Input {...p} inputMode="decimal" value={f.par} onChange={(e) => setF({ ...f, par: e.target.value })} />}</Field>
        <ErrorNotice error={save.error ?? remove.error} className="col-span-full" />
      </div>
    </Dialog>
  );
}

export function ReceiveDialog({ items, onClose }: { items: StockItem[]; onClose: () => void }) {
  const { api } = useSession();
  const currency = useCurrency();
  const suppliers = useSuppliers();
  const [supplier, setSupplier] = useState("");
  const [reference, setReference] = useState("");
  const [rows, setRows] = useState([{ item: items[0]?.id ?? "", quantity: "", cost: "" }]);
  const lines = rows.map((r) => ({ stock_item_id: r.item, quantity_milli: toMilli(r.quantity) ?? 0, unit_cost: minor(r.cost, currency) }));
  const good = lines.every((l) => l.stock_item_id && l.quantity_milli > 0 && l.unit_cost);
  const run = useAction(
    () => ok(api.POST("/api/v1/stock/receipts", { body: { supplier_id: supplier || null, reference: reference.trim() || null, lines: lines.map((l) => ({ ...l, unit_cost: l.unit_cost! })) } })),
    { success: "Delivery added to stock.", onDone: onClose },
  );
  const change = (n: number, v: Partial<(typeof rows)[number]>) => setRows(rows.map((r, i) => (i === n ? { ...r, ...v } : r)));
  const unit = (id: string) => items.find((i) => i.id === id)?.unit ?? "unit";
  return (
    <Dialog open size="lg" onClose={onClose} title="Receive delivery" footer={<Button disabled={!good || run.isPending} onClick={() => run.mutate(undefined)}>Add to stock</Button>}>
      <div className="grid gap-4">
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Supplier">
            {(p) => (
              <Select {...p} value={supplier} onChange={(e) => setSupplier(e.target.value)}>
                <option value="">Not recorded</option>
                {suppliers.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
              </Select>
            )}
          </Field>
          <Field label="Invoice or delivery number">{(p) => <Input {...p} maxLength={60} value={reference} onChange={(e) => setReference(e.target.value)} />}</Field>
        </div>
        {rows.map((r, n) => (
          <div key={n} className="grid items-end gap-3 sm:grid-cols-[2fr_1fr_1fr_auto]">
            <Field label="Item">
              {(p) => <Select {...p} value={r.item} onChange={(e) => change(n, { item: e.target.value })}>{items.map((i) => <option key={i.id} value={i.id}>{i.name} ({AREAS[i.area]})</option>)}</Select>}
            </Field>
            <Field label={`Quantity (${unit(r.item)})`}>{(p) => <Input {...p} inputMode="decimal" value={r.quantity} onChange={(e) => change(n, { quantity: e.target.value })} />}</Field>
            <AmountField label={`Cost per ${unit(r.item)}`} currency={currency} value={r.cost} onChange={(cost) => change(n, { cost })} />
            <Button variant="ghost" disabled={rows.length === 1} aria-label={`Remove line ${n + 1}`} onClick={() => setRows(rows.filter((_, i) => i !== n))}>Remove</Button>
          </div>
        ))}
        <Button variant="secondary" className="justify-self-start" onClick={() => setRows([...rows, { item: items.find((i) => !rows.some((r) => r.item === i.id))?.id ?? "", quantity: "", cost: "" }])}>Add a line</Button>
        <ErrorNotice error={run.error} />
      </div>
    </Dialog>
  );
}

export function CountDialog({ items, onClose }: { items: StockItem[]; onClose: () => void }) {
  const { api } = useSession();
  const [counted, setCounted] = useState<Record<string, string>>({});
  const [note, setNote] = useState("");
  const filled = items.filter((i) => (counted[i.id] ?? "").trim() !== "");
  const lines = filled.map((i) => ({ stock_item_id: i.id, counted_milli: toMilli(counted[i.id] ?? "") }));
  const good = lines.length > 0 && lines.every((l) => l.counted_milli != null);
  const run = useAction(
    () => ok(api.POST("/api/v1/stock/counts", { body: { note: note.trim() || null, lines: lines.map((l) => ({ ...l, counted_milli: l.counted_milli! })) } })),
    { success: "Count saved.", onDone: onClose },
  );
  return (
    <Dialog open size="lg" onClose={onClose} title="Stock count" description="Enter what is really on the shelf. Items left empty stay as they are." footer={<Button disabled={!good || run.isPending} onClick={() => run.mutate(undefined)}>Save count of {filled.length}</Button>}>
      <div className="grid gap-3 sm:grid-cols-2">
        {items.map((i) => (
          <Field key={i.id} label={`${i.name} (${i.unit})`} hint={`${AREAS[i.area]}, recorded: ${quantity(i.on_hand_milli)}`}>
            {(p) => <Input {...p} inputMode="decimal" value={counted[i.id] ?? ""} onChange={(e) => setCounted({ ...counted, [i.id]: e.target.value })} />}
          </Field>
        ))}
        <Field label="Note">{(p) => <Input {...p} maxLength={200} value={note} onChange={(e) => setNote(e.target.value)} />}</Field>
        <ErrorNotice error={run.error} className="col-span-full" />
      </div>
    </Dialog>
  );
}

export function WasteDialog({ item, onClose }: { item: StockItem; onClose: () => void }) {
  const { api } = useSession();
  const [amount, setAmount] = useState("");
  const [reason, setReason] = useState("");
  const milli = toMilli(amount);
  const run = useAction(
    () => ok(api.POST("/api/v1/stock/waste", { body: { stock_item_id: item.id, quantity_milli: milli!, reason } })),
    { success: "Written off.", onDone: onClose },
  );
  return (
    <Dialog open size="sm" onClose={onClose} title={`Write off ${item.name}`} footer={<Button disabled={!milli || reason.trim().length < 2 || run.isPending} onClick={() => run.mutate(undefined)}>Write off</Button>}>
      <div className="grid gap-3">
        <Field label={`Quantity (${item.unit})`}>{(p) => <Input {...p} autoFocus inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} />}</Field>
        <Field label="Reason" hint="Broken, expired, staff meal…">{(p) => <Input {...p} maxLength={200} value={reason} onChange={(e) => setReason(e.target.value)} />}</Field>
        <ErrorNotice error={run.error} />
      </div>
    </Dialog>
  );
}
