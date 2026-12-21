"use client";

import type { components } from "@diyneco/api-client";
import { useEffect, useState } from "react";

import { API_URL } from "./config";
import { useSession } from "./Session";

type Page = components["schemas"]["ReviewPage"];
const LABELS: Record<string, string> = { cleanliness: "Cleanliness", location: "Location", staff: "Staff", comfort: "Comfort", facilities: "Facilities", value: "Value for money" };

/** Reviews from guests who stayed (D109). Anyone may report one; Diyneco decides. */
export function Reviews({ slug }: { slug: string }) {
  const { t } = useSession();
  const [page, setPage] = useState<Page | null>(null);
  const [reported, setReported] = useState<string | null>(null);
  useEffect(() => {
    fetch(`${API_URL}/api/v1/marketplace/properties/${encodeURIComponent(slug)}/reviews`)
      .then((r) => (r.ok ? r.json() : null))
      .then(setPage)
      .catch(() => setPage(null));
  }, [slug]);
  if (!page) return null;
  return (
    <section aria-labelledby="reviews" className="grid gap-4">
      <h2 id="reviews" className="font-display text-xl font-semibold">
        Guest reviews {page.count ? <span className="text-muted">({page.count})</span> : null}
      </h2>
      {page.count === 0 ? (
        <p className="text-sm text-muted">No reviews yet. Only guests who stayed can review, so every review here is real.</p>
      ) : (
        <>
          <div className="flex flex-wrap items-center gap-6 rounded-xl border border-line bg-surface p-4">
            <p className="flex h-16 w-16 items-center justify-center rounded-xl bg-brand font-display text-2xl font-bold text-white">{page.rating?.toFixed(1)}</p>
            <ul className="grid flex-1 grid-cols-2 gap-x-6 gap-y-1 text-sm sm:grid-cols-3">
              {Object.entries(page.scores).map(([k, v]) => (
                <li key={k} className="flex justify-between gap-2">
                  <span className="text-muted">{LABELS[k] ?? k}</span>
                  <strong>{v.toFixed(1)}</strong>
                </li>
              ))}
            </ul>
          </div>
          <ul className="grid gap-4">
            {page.data.map((r) => (
              <li key={r.id} className="rounded-xl border border-line bg-surface p-4">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <p className="font-semibold">{r.title ?? "Review"}</p>
                    <p className="text-xs text-muted">
                      {r.reviewer_name} · stayed {r.stayed_on} · {t.verified}
                    </p>
                  </div>
                  <span className="rounded-lg bg-tint px-2 py-1 font-bold text-blue">{r.overall}/10</span>
                </div>
                {r.body ? <p className="mt-2 whitespace-pre-line text-sm">{r.body}</p> : null}
                {r.response ? (
                  <div className="mt-3 rounded-lg bg-surface-2 p-3 text-sm">
                    <p className="text-xs font-semibold text-muted">Response from the property</p>
                    <p className="mt-1 whitespace-pre-line">{r.response}</p>
                  </div>
                ) : null}
                <button
                  type="button"
                  className="mt-2 text-xs text-muted hover:underline"
                  disabled={reported === r.id}
                  onClick={async () => {
                    const res = await fetch(`${API_URL}/api/v1/marketplace/properties/${encodeURIComponent(slug)}/reviews/${r.id}/report`, {
                      method: "POST",
                      headers: { "Content-Type": "application/json" },
                      body: JSON.stringify({ reason: "other" }),
                    });
                    if (res.ok) setReported(r.id);
                  }}
                >
                  {reported === r.id ? "Reported. Thank you." : "Report this review"}
                </button>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}

const SCORES = ["cleanliness", "location", "staff", "comfort", "facilities", "value"] as const;

export function WriteReview({ reference, onDone }: { reference: string; onDone: () => void }) {
  const [overall, setOverall] = useState(8);
  const [scores, setScores] = useState<Record<string, number>>({});
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  return (
    <form
      className="mt-3 grid gap-3 rounded-xl border border-line bg-surface-2 p-4 text-sm"
      onSubmit={async (e) => {
        e.preventDefault();
        setProblem(null);
        const { call, problemText } = await import("./client");
        try {
          await call("POST", `/customer/bookings/${reference}/review`, { overall, ...scores, title: title.trim() || null, body: body.trim() || null });
          onDone();
        } catch (err) {
          setProblem(problemText(err));
        }
      }}
    >
      <label className="grid gap-1">
        Overall ({overall}/10)
        <input type="range" min={1} max={10} value={overall} onChange={(e) => setOverall(Number(e.target.value))} />
      </label>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
        {SCORES.map((k) => (
          <label key={k} className="grid gap-1">
            {LABELS[k]}
            <select className="rounded border border-line bg-surface px-2 py-1" value={scores[k] ?? ""} onChange={(e) => setScores({ ...scores, [k]: Number(e.target.value) || undefined } as Record<string, number>)}>
              <option value="">—</option>
              {Array.from({ length: 10 }, (_, i) => 10 - i).map((n) => (
                <option key={n} value={n}>{n}</option>
              ))}
            </select>
          </label>
        ))}
      </div>
      <input className="rounded border border-line px-3 py-2" placeholder="Title (optional)" maxLength={120} value={title} onChange={(e) => setTitle(e.target.value)} />
      <textarea className="rounded border border-line px-3 py-2" rows={4} maxLength={4000} placeholder="What did you like? What could be better?" value={body} onChange={(e) => setBody(e.target.value)} />
      {problem ? <p className="text-crit" role="alert">{problem}</p> : null}
      <button className="justify-self-start rounded-lg bg-blue px-4 py-2 font-semibold text-white">Publish review</button>
    </form>
  );
}
