"use client";

import { type components, formatMoney, ok } from "@diyneco/api-client";
import { Badge, Button, Card, Dialog, EmptyState, ErrorNotice, Field, Input, Select, Skeleton, Table, Td, Th } from "@diyneco/shared-ui";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { useAction } from "../../common";
import { useSession } from "../../session";
import { quantity, toMilli } from "../shared";
import { AREAS, type StockItem } from "./Stock";

type Recipe = components["schemas"]["RecipeOut"];

/** What one portion of each menu item uses, what that costs, and whether it is alcohol. */
export function Recipes({ items, manage }: { items: StockItem[]; manage: boolean }) {
  const { api } = useSession();
  const [open, setOpen] = useState<Recipe | null>(null);
  const q = useQuery({ queryKey: ["recipes"], queryFn: () => ok(api.GET("/api/v1/stock/recipes")) });
  const rows = q.data?.data ?? [];
  return (
    <section className="grid gap-4">
      <ErrorNotice error={q.error} />
      {q.isLoading ? <Skeleton className="h-40" /> : null}
      {q.data && !rows.length ? <EmptyState title="No menu items yet" body="Add dishes and drinks under Menu first." /> : null}
      {rows.length ? (
        <Card>
          <Table>
            <thead><tr><Th>Menu item</Th><Th>Uses</Th><Th className="text-right">Cost</Th><Th className="text-right">Price</Th><Th /></tr></thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.menu_item_id}>
                  <Td>{r.name} {r.is_alcohol ? <Badge tone="warn">alcohol</Badge> : null}</Td>
                  <Td className="text-sm text-muted">{r.lines.map((l) => `${quantity(l.quantity_milli)} ${l.unit} ${l.name}`).join(", ") || "Not set"}</Td>
                  <Td className="text-right tabular-nums">{r.lines.length ? formatMoney(r.cost) : ""}</Td>
                  <Td className="text-right tabular-nums">{formatMoney(r.price)}</Td>
                  <Td className="text-right">{manage ? <Button variant="ghost" aria-label={`Recipe for ${r.name}`} onClick={() => setOpen(r)}>Edit</Button> : null}</Td>
                </tr>
              ))}
            </tbody>
          </Table>
        </Card>
      ) : null}
      {open ? <RecipeDialog recipe={open} items={items} onClose={() => setOpen(null)} /> : null}
    </section>
  );
}

function RecipeDialog({ recipe, items, onClose }: { recipe: Recipe; items: StockItem[]; onClose: () => void }) {
  const { api } = useSession();
  const [alcohol, setAlcohol] = useState(recipe.is_alcohol);
  const [lines, setLines] = useState(recipe.lines.map((l) => ({ id: l.stock_item_id, quantity: String(l.quantity_milli / 1000) })));
  const unused = items.filter((i) => !lines.some((l) => l.id === i.id));
  const good = lines.every((l) => (toMilli(l.quantity) ?? 0) > 0);
  const save = useAction(
    () =>
      ok(
        api.PUT("/api/v1/stock/recipes/{menu_item_id}", {
          params: { path: { menu_item_id: recipe.menu_item_id } },
          body: { is_alcohol: alcohol, lines: lines.map((l) => ({ stock_item_id: l.id, quantity_milli: toMilli(l.quantity)! })) },
        }),
      ),
    { success: (r) => `${r.name} costs ${formatMoney(r.cost)} to make.`, onDone: onClose },
  );
  return (
    <Dialog open onClose={onClose} title={`Recipe: ${recipe.name}`} description="What one portion takes out of stock." footer={<Button disabled={!good || save.isPending} onClick={() => save.mutate(undefined)}>Save recipe</Button>}>
      <div className="grid gap-3">
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={alcohol} onChange={(e) => setAlcohol(e.target.checked)} /> Contains alcohol: ask staff to check the guests&apos; age
        </label>
        {lines.map((l, n) => {
          const item = items.find((i) => i.id === l.id);
          return (
            <div key={l.id} className="flex items-end gap-2">
              <Field label={`${item?.name ?? "Item"} (${item?.unit ?? ""})`}>
                {(p) => <Input {...p} inputMode="decimal" value={l.quantity} onChange={(e) => setLines(lines.map((x, i) => (i === n ? { ...x, quantity: e.target.value } : x)))} />}
              </Field>
              <Button variant="ghost" aria-label={`Remove ${item?.name ?? "item"}`} onClick={() => setLines(lines.filter((_, i) => i !== n))}>Remove</Button>
            </div>
          );
        })}
        {unused.length ? (
          <Field label="Add an ingredient">
            {(p) => (
              <Select {...p} value="" onChange={(e) => e.target.value && setLines([...lines, { id: e.target.value, quantity: "1" }])}>
                <option value="">Choose…</option>
                {unused.map((i) => <option key={i.id} value={i.id}>{i.name} ({AREAS[i.area]})</option>)}
              </Select>
            )}
          </Field>
        ) : null}
        <ErrorNotice error={save.error} />
      </div>
    </Dialog>
  );
}
