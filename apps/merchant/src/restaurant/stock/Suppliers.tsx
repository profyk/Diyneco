"use client";

import { type components, ok } from "@diyneco/api-client";
import { Button, Dialog, EmptyState, ErrorNotice, Field, Input, Skeleton } from "@diyneco/shared-ui";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { useAction } from "../../common";
import { useSession } from "../../session";

type Supplier = components["schemas"]["SupplierOut"];

export function Suppliers({ manage }: { manage: boolean }) {
  const { api } = useSession();
  const [open, setOpen] = useState<Supplier | "new" | null>(null);
  const q = useQuery({ queryKey: ["suppliers"], queryFn: () => ok(api.GET("/api/v1/stock/suppliers")) });
  const rows = q.data?.data ?? [];
  return (
    <section className="grid gap-4">
      {manage ? <Button className="justify-self-start" onClick={() => setOpen("new")}>Add supplier</Button> : null}
      <ErrorNotice error={q.error} />
      {q.isLoading ? <Skeleton className="h-24" /> : null}
      {q.data && !rows.length ? <EmptyState title="No suppliers yet" /> : null}
      <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {rows.map((s) => (
          <li key={s.id} className="rounded-card border border-line bg-surface p-4 text-sm">
            <p className="font-semibold">{s.name}</p>
            {[s.phone, s.email, s.note].filter(Boolean).map((x) => <p key={x} className="text-muted">{x}</p>)}
            {manage ? <Button variant="ghost" className="mt-2" aria-label={`Edit ${s.name}`} onClick={() => setOpen(s)}>Edit</Button> : null}
          </li>
        ))}
      </ul>
      {open ? <SupplierDialog supplier={open === "new" ? null : open} onClose={() => setOpen(null)} /> : null}
    </section>
  );
}

function SupplierDialog({ supplier, onClose }: { supplier: Supplier | null; onClose: () => void }) {
  const { api } = useSession();
  const [f, setF] = useState({ name: supplier?.name ?? "", phone: supplier?.phone ?? "", email: supplier?.email ?? "", note: supplier?.note ?? "" });
  const save = useAction(
    () => {
      const body = { name: f.name.trim(), phone: f.phone.trim() || null, email: f.email.trim() || null, note: f.note.trim() || null };
      return supplier
        ? ok(api.PUT("/api/v1/stock/suppliers/{supplier_id}", { params: { path: { supplier_id: supplier.id } }, body }))
        : ok(api.POST("/api/v1/stock/suppliers", { body }));
    },
    { success: "Supplier saved.", onDone: onClose },
  );
  return (
    <Dialog open onClose={onClose} title={supplier ? `Edit ${supplier.name}` : "Add supplier"} footer={<Button disabled={f.name.trim().length < 2 || save.isPending} onClick={() => save.mutate(undefined)}>Save supplier</Button>}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Supplier name">{(p) => <Input {...p} autoFocus maxLength={120} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />}</Field>
        <Field label="Phone">{(p) => <Input {...p} type="tel" maxLength={40} value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} />}</Field>
        <Field label="Email">{(p) => <Input {...p} type="email" maxLength={254} value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} />}</Field>
        <Field label="Note">{(p) => <Input {...p} maxLength={500} value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} />}</Field>
        <ErrorNotice error={save.error} className="col-span-full" />
      </div>
    </Dialog>
  );
}
