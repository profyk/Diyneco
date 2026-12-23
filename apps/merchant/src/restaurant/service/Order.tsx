"use client";

import { type components, formatMoney, ok } from "@diyneco/api-client";
import { Button, Dialog, ErrorNotice, Field, Input, Select, Skeleton } from "@diyneco/shared-ui";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { useAction } from "../../common";
import { useSession } from "../../session";
import type { Check } from "../shared";
import { needsAgeCheck } from "./BillDialog";
import { billName } from "./Bills";

type MenuItem = components["schemas"]["ItemOut"];
type Line = { item: MenuItem; quantity: number; options: string[]; note: string; course: number };

/** Taking an order: tap dishes, choose options, then send to the kitchen and bar or keep for
 * later. Prices shown are the menu's; the server prices the order itself. */
export function Order({ check, onClose }: { check: Check; onClose: () => void }) {
  const { api } = useSession();
  const menu = useQuery({ queryKey: ["menu-items"], queryFn: () => ok(api.GET("/api/v1/menu/items")) });
  const categories = useQuery({ queryKey: ["menu-categories"], queryFn: () => ok(api.GET("/api/v1/menu/categories")) });
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState("");
  const [lines, setLines] = useState<Line[]>([]);
  const add = useAction(
    ({ send, age }: { send: boolean; age: boolean }) =>
      ok(
        api.POST("/api/v1/checks/{check_id}/items", {
          params: { path: { check_id: check.id } },
          body: {
            send,
            age_confirmed: age,
            lines: lines.map((l) => ({ menu_item_id: l.item.id, quantity: l.quantity, modifier_option_ids: l.options, note: l.note.trim() || null, course: l.course })),
          },
        }),
      ),
    { onDone: onClose },
  );
  const wanted = search.trim().toLowerCase();
  const items = (menu.data?.data ?? []).filter(
    (i) => i.is_available && (!category || i.category_id === category) && (!wanted || i.name.toLowerCase().includes(wanted)),
  );
  const change = (n: number, values: Partial<Line>) => setLines(lines.map((l, i) => (i === n ? { ...l, ...values } : l)));
  const pick = (item: MenuItem) => {
    const same = lines.findIndex((l) => l.item.id === item.id && !l.options.length && !l.note && !item.modifier_groups.length);
    if (same >= 0) change(same, { quantity: lines[same]!.quantity + 1 });
    else setLines([...lines, { item, quantity: 1, options: [], note: "", course: 1 }]);
  };
  const age = needsAgeCheck(add.error);
  return (
    <Dialog
      open
      size="lg"
      onClose={onClose}
      title={`Order for ${billName(check).toLowerCase()}`}
      footer={
        <div className="flex w-full flex-wrap justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>Back</Button>
          <Button variant="secondary" disabled={!lines.length || add.isPending} onClick={() => add.mutate({ send: false, age })}>Add, send later</Button>
          <Button disabled={!lines.length || add.isPending} onClick={() => add.mutate({ send: true, age })}>{age ? "Age checked: send now" : "Send now"}</Button>
        </div>
      }
    >
      <div className="grid gap-4 md:grid-cols-2">
        <div className="grid h-fit gap-3">
          <div className="grid grid-cols-2 gap-2">
            <Field label="Find">{(p) => <Input {...p} type="search" value={search} onChange={(e) => setSearch(e.target.value)} />}</Field>
            <Field label="Section">
              {(p) => (
                <Select {...p} value={category} onChange={(e) => setCategory(e.target.value)}>
                  <option value="">All</option>
                  {(categories.data?.data ?? []).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                </Select>
              )}
            </Field>
          </div>
          <ErrorNotice error={menu.error} />
          {menu.isLoading ? <Skeleton className="h-40" /> : null}
          <div className="grid max-h-96 grid-cols-2 gap-2 overflow-y-auto">
            {items.map((i) => (
              <button key={i.id} type="button" onClick={() => pick(i)} className="rounded-card border border-line bg-surface p-3 text-left text-sm hover:border-blue">
                <span className="block font-semibold">{i.name}</span>
                <span className="text-muted">{formatMoney(i.price)}</span>
              </button>
            ))}
          </div>
        </div>
        <div className="grid h-fit gap-3">
          <h3 className="font-semibold">This order</h3>
          {!lines.length ? <p className="text-sm text-muted">Tap a dish or drink to add it.</p> : null}
          <ul className="grid gap-3">
            {lines.map((l, n) => (
              <li key={n} className="grid gap-2 rounded-card border border-line p-3 text-sm">
                <div className="flex items-center gap-2">
                  <span className="flex-1 font-semibold">{l.item.name}</span>
                  <Button variant="secondary" aria-label={`One less ${l.item.name}`} onClick={() => (l.quantity > 1 ? change(n, { quantity: l.quantity - 1 }) : setLines(lines.filter((_, i) => i !== n)))}>−</Button>
                  <span className="w-6 text-center tabular-nums">{l.quantity}</span>
                  <Button variant="secondary" aria-label={`One more ${l.item.name}`} onClick={() => change(n, { quantity: Math.min(99, l.quantity + 1) })}>+</Button>
                </div>
                {l.item.modifier_groups.map((g) => (
                  <fieldset key={g.id}>
                    <legend className="text-xs text-muted">{g.name}{g.min_select ? ` (choose ${g.min_select})` : ""}</legend>
                    <div className="flex flex-wrap gap-1.5">
                      {g.options.map((o) => {
                        const on = l.options.includes(o.id);
                        const others = g.max_select === 1 ? l.options.filter((x) => !g.options.some((y) => y.id === x)) : l.options;
                        return (
                          <button key={o.id} type="button" aria-pressed={on} onClick={() => change(n, { options: on ? l.options.filter((x) => x !== o.id) : [...others, o.id] })} className={`rounded-full border px-2.5 py-1 ${on ? "border-blue bg-tint text-blue" : "border-line"}`}>
                            {o.name}{o.price_delta.amount_minor ? ` +${formatMoney(o.price_delta)}` : ""}
                          </button>
                        );
                      })}
                    </div>
                  </fieldset>
                ))}
                <div className="grid grid-cols-[1fr_110px] gap-2">
                  <Input aria-label={`Note for ${l.item.name}`} placeholder="Note for the kitchen" maxLength={200} value={l.note} onChange={(e) => change(n, { note: e.target.value })} />
                  <Select aria-label={`Course for ${l.item.name}`} value={l.course} onChange={(e) => change(n, { course: Number(e.target.value) })}>
                    {[1, 2, 3, 4].map((x) => <option key={x} value={x}>Course {x}</option>)}
                  </Select>
                </div>
              </li>
            ))}
          </ul>
          <ErrorNotice error={add.error} />
        </div>
      </div>
    </Dialog>
  );
}
