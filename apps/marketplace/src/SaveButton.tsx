"use client";

import { useEffect, useState } from "react";

import { call } from "./client";
import { useSession } from "./Session";

export function SaveButton({ propertyId }: { propertyId: string }) {
  const { customer } = useSession();
  const [saved, setSaved] = useState(false);
  useEffect(() => {
    if (!customer) return;
    call<{ data: string[] }>("GET", "/customer/favourites")
      .then((r) => setSaved(r.data.includes(propertyId)))
      .catch(() => undefined);
  }, [customer, propertyId]);
  if (!customer) return null;
  return (
    <button
      type="button"
      aria-pressed={saved}
      onClick={async () => {
        const next = !saved;
        setSaved(next);
        try {
          await call(next ? "PUT" : "DELETE", `/customer/favourites/${propertyId}`);
        } catch {
          setSaved(!next);
        }
      }}
      className="rounded-full border border-line bg-surface px-3 py-1.5 text-sm hover:bg-surface-2"
    >
      {saved ? "♥ Saved" : "♡ Save"}
    </button>
  );
}
