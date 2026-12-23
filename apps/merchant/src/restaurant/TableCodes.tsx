"use client";

import { ok } from "@diyneco/api-client";
import { Button, Dialog, ErrorNotice, Skeleton } from "@diyneco/shared-ui";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { useAction } from "../common";
import { useSession } from "../session";
import type { Outlet } from "./shared";

/** QR codes for the tables: guests scan one to see the menu and order (D120). */
export function TableCodes({ outlet, onClose }: { outlet: Outlet; onClose: () => void }) {
  const { api } = useSession();
  const qc = useQueryClient();
  const key = ["table-codes", outlet.id];
  const [asking, setAsking] = useState<string | null>(null);
  const q = useQuery({ queryKey: key, queryFn: () => ok(api.GET("/api/v1/outlets/{outlet_id}/table-codes", { params: { path: { outlet_id: outlet.id } } })) });
  const replace = useAction(
    (id: string) => ok(api.POST("/api/v1/outlets/{outlet_id}/table-codes/{resource_id}/replace", { params: { path: { outlet_id: outlet.id, resource_id: id } } })),
    { success: "New code made. The old one no longer works.", onDone: (data) => { setAsking(null); qc.setQueryData(key, data); } },
  );
  const codes = q.data?.data ?? [];
  return (
    <Dialog
      open
      size="lg"
      onClose={onClose}
      title={`Table codes · ${outlet.name}`}
      description="Print one for each table. It opens the menu, and guests can order once a waiter has opened a bill for the table."
      footer={<Button disabled={!codes.length} onClick={() => print(outlet.name, codes)}>Print all</Button>}
    >
      {q.isLoading ? <Skeleton className="h-40" /> : null}
      <ErrorNotice error={q.error ?? replace.error} />
      {outlet.guest_orders === "off" ? <p className="mb-3 rounded-lg bg-warn-bg p-3 text-sm text-warn">Ordering from the table is switched off, so these codes do not open. Edit the restaurant to switch it on.</p> : null}
      {q.data && !codes.length ? <p className="text-sm text-muted">Add tables first.</p> : null}
      <ul className="grid grid-cols-2 gap-4 sm:grid-cols-3">
        {codes.map((c) => (
          <li key={c.id} className="grid justify-items-center gap-2 rounded-xl border border-line p-3">
            <img src={c.qr_svg} alt={`QR code for table ${c.label}`} className="w-full max-w-40 rounded" />
            <span className="font-semibold">Table {c.label}</span>
            <Button size="sm" variant="ghost" disabled={replace.isPending} onBlur={() => setAsking(null)} onClick={() => (asking === c.id ? replace.mutate(c.id) : setAsking(c.id))}>
              {asking === c.id ? "Old code stops working: sure?" : "Replace code"}
            </Button>
          </li>
        ))}
      </ul>
    </Dialog>
  );
}

/** One card per table in a print window; built from elements, so names are never read as HTML. */
function print(name: string, codes: { label: string; qr_svg: string }[]) {
  const w = window.open("", "_blank", "width=800,height=900");
  if (!w) return;
  const d = w.document;
  d.title = `Table codes ${name}`;
  const style = d.createElement("style");
  style.textContent =
    "body{font-family:sans-serif;margin:0;display:grid;grid-template-columns:1fr 1fr;color:#0B2350}section{height:128mm;display:grid;place-content:center;justify-items:center;text-align:center;border:1px dashed #ccc;break-inside:avoid}img{width:62mm}h1{font-size:22px;margin:0}h2{font-size:34px;margin:6px 0}p{margin:0;font-size:15px}";
  d.head.append(style);
  const loads = codes.map((c) => {
    const card = d.createElement("section");
    const line = (tag: string, text: string) => {
      const el = d.createElement(tag);
      el.textContent = text;
      return el;
    };
    const img = d.createElement("img");
    const loaded = new Promise((r) => { img.onload = r; img.onerror = r; });
    img.src = c.qr_svg;
    card.append(line("h1", name), img, line("h2", `Table ${c.label}`), line("p", "Scan to see the menu and order"));
    d.body.append(card);
    return loaded;
  });
  void Promise.all(loads).then(() => w.print());
}
