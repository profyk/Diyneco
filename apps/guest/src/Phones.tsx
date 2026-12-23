"use client";

import { type createApi, ok } from "@diyneco/api-client";
import { Button, Dialog, ErrorNotice, Spinner } from "@diyneco/shared-ui";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

type Api = ReturnType<typeof createApi>;

/** Lets the people in this room use their own phones for the same stay (D118). */
export function PhoneButton({ api }: { api: Api }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button size="lg" variant="secondary" onClick={() => setOpen(true)}>
        Use your phone
      </Button>
      {open ? <PhoneDialog api={api} onClose={() => setOpen(false)} /> : null}
    </>
  );
}

function PhoneDialog({ api, onClose }: { api: Api; onClose: () => void }) {
  const qc = useQueryClient();
  const [removing, setRemoving] = useState<string | null>(null);
  const [problem, setProblem] = useState<unknown>(null);
  // Codes last five minutes and work once; a fresh one replaces it before it runs out, or as
  // soon as someone has used it (joining changes the list of phones, which refreshes this).
  const phones = useQuery({ queryKey: ["phones"], queryFn: () => ok(api.GET("/api/v1/guest/phones")), refetchInterval: 10_000 });
  const joined = phones.data?.data ?? [];
  const code = useQuery({
    queryKey: ["phone-code", joined.length],
    queryFn: () => ok(api.POST("/api/v1/guest/phone-code")),
    enabled: phones.isSuccess,
    refetchInterval: 4 * 60_000,
    staleTime: Infinity,
    gcTime: 0,
    retry: false,
  });
  return (
    <Dialog
      open
      onClose={onClose}
      size="lg"
      title="Use your phone"
      description="Order, ask for help and see your bill from your own phone. It shows the same stay as this tablet, and both sign out when you check out."
      footer={<Button size="lg" onClick={onClose}>Done</Button>}
    >
      <div className="flex flex-col items-center gap-4 text-center">
        {code.error ? <ErrorNotice error={code.error} /> : null}
        {code.data ? (
          <>
            <img src={code.data.qr_svg} alt="QR code that opens your stay on your phone" className="size-64 rounded-xl" />
            <p className="text-lg">Scan it with your phone camera, or enter this code under “My stay” in Diyneco:</p>
            <p className="font-mono text-4xl font-semibold tracking-widest text-ink">{code.data.code}</p>
            <p className="text-sm text-muted">The code works once. A new one appears for the next phone.</p>
          </>
        ) : code.error ? null : (
          <Spinner className="size-8 text-muted" />
        )}
      </div>
      {joined.length ? (
        <div className="mt-6">
          <h3 className="font-semibold text-ink">Phones on this stay</h3>
          <ul className="divide-y divide-line">
            {joined.map((p) => (
              <li key={p.id} className="flex items-center justify-between gap-3 py-2 text-lg">
                {p.name}
                <Button
                  variant="ghost"
                  loading={removing === p.id}
                  onClick={async () => {
                    setRemoving(p.id);
                    setProblem(null);
                    try {
                      await ok(api.DELETE("/api/v1/guest/phones/{phone_id}", { params: { path: { phone_id: p.id } } }));
                      await qc.invalidateQueries({ queryKey: ["phones"] });
                    } catch (e) {
                      setProblem(e);
                    } finally {
                      setRemoving(null);
                    }
                  }}
                >
                  Remove
                </Button>
              </li>
            ))}
          </ul>
          {problem ? <ErrorNotice error={problem} /> : null}
        </div>
      ) : null}
    </Dialog>
  );
}
