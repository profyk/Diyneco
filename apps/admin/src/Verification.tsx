"use client";

import { type components, formatDate, formatTime, ok } from "@diyneco/api-client";
import {
  Badge,
  Button,
  Card,
  CardHeader,
  Dialog,
  EmptyState,
  ErrorNotice,
  Field,
  Input,
  PageHeader,
  Select,
  Skeleton,
  Table,
  Td,
  Textarea,
  Th,
} from "@diyneco/shared-ui";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";

import { label, useAction } from "./common";
import { useSession } from "./session";

// The verification desk (D99): Diyneco staff check a property's business, documents and listing
// before it may carry the Diyneco Verified mark. Every decision is attributed to the person who
// made it and needs step-up; the score is internal and never shown to the property or the public.

type Detail = components["schemas"]["CaseDetail"];
type CaseStatus = components["schemas"]["CaseOut"]["status"];
type CheckStatus = components["schemas"]["CheckIn"]["status"];
type Tone = "neutral" | "info" | "good" | "warn" | "crit" | "teal";

const TONES: Record<string, Tone> = {
  submitted: "warn",
  under_review: "info",
  more_info_required: "neutral",
  approved: "good",
  rejected: "crit",
  suspended: "crit",
  expired: "warn",
  passed: "good",
  failed: "crit",
  pending: "neutral",
  not_applicable: "neutral",
  accepted: "good",
};
const FILTERS: [CaseStatus | "", string][] = [
  ["", "Every case"],
  ["submitted", "Waiting"],
  ["under_review", "Under review"],
  ["more_info_required", "Waiting for the property"],
  ["approved", "Approved"],
  ["suspended", "Suspended"],
  ["rejected", "Rejected"],
  ["expired", "Expired"],
];

export function VerificationQueue() {
  const { api } = useSession();
  const [status, setStatus] = useState<CaseStatus | "">("");
  const queue = useQuery({
    queryKey: ["verification", status],
    queryFn: () => ok(api.GET("/api/v1/admin/verification", { params: { query: { status: status || undefined } } })),
    refetchInterval: 60_000,
  });
  const rows = queue.data?.data ?? [];
  return (
    <>
      <PageHeader
        title="Verification"
        description="Properties asking to be verified for the marketplace, oldest first."
        actions={
          <Select aria-label="Status" value={status} onChange={(e) => setStatus(e.target.value as CaseStatus | "")} className="w-auto">
            {FILTERS.map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </Select>
        }
      />
      <ErrorNotice error={queue.error} />
      {queue.isLoading ? <Skeleton className="h-48" /> : null}
      {!queue.isLoading && rows.length === 0 ? (
        <EmptyState title="Nothing here" body="No property is waiting with this status." />
      ) : null}
      {rows.length ? (
        <Card className="overflow-x-auto">
          <Table>
            <thead>
              <tr>
                <Th>Property</Th>
                <Th>Country</Th>
                <Th>Status</Th>
                <Th>Submitted</Th>
                <Th>Checks done</Th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.case_id}>
                  <Td>
                    <Link className="font-medium text-brand hover:underline" href={`/verification/${r.hotel_id}/${r.case_id}`}>
                      {r.hotel_name}
                    </Link>
                    <div className="text-xs text-muted">
                      {r.hotel_code} · {label(r.property_type ?? "property")}
                    </div>
                  </Td>
                  <Td>{r.country}</Td>
                  <Td>
                    <Badge tone={TONES[r.status] ?? "neutral"}>{label(r.status)}</Badge>
                  </Td>
                  <Td className="tabular-nums">{r.submitted_at ? `${formatDate(r.submitted_at)} ${formatTime(r.submitted_at)}` : "—"}</Td>
                  <Td className="tabular-nums">
                    {r.checks_passed} / {r.checks_total}
                  </Td>
                </tr>
              ))}
            </tbody>
          </Table>
        </Card>
      ) : null}
    </>
  );
}

export function VerificationCase({ hotelId, caseId }: { hotelId: string; caseId: string }) {
  const { api, can } = useSession();
  const decide = can("platform.verification.decide");
  const moderate = can("platform.listings.moderate");
  const detail = useQuery({
    queryKey: ["verification-case", hotelId, caseId],
    queryFn: () =>
      ok(
        api.GET("/api/v1/admin/verification/{hotel_id}/cases/{case_id}", {
          params: { path: { hotel_id: hotelId, case_id: caseId } },
        }),
      ),
  });
  const path = { params: { path: { hotel_id: hotelId, case_id: caseId } } };
  const start = useAction(() => ok(api.POST("/api/v1/admin/verification/{hotel_id}/cases/{case_id}/start", path)), {
    success: "You are reviewing this property.",
  });
  const [dialog, setDialog] = useState<null | "approve" | "reject" | "info" | "suspend" | "reopen">(null);
  const [idNumber, setIdNumber] = useState<string | null>(null);
  const reveal = useAction(
    () => ok(api.POST("/api/v1/admin/verification/{hotel_id}/id-number", { params: { path: { hotel_id: hotelId } } })),
    { onDone: (r) => setIdNumber(r.id_number ?? "Not given") },
  );
  const listing = useAction(
    (body: { action: "suspend" | "restore"; reason: string | null }) =>
      ok(
        api.POST("/api/v1/admin/verification/{hotel_id}/listing/moderation", {
          params: { path: { hotel_id: hotelId } },
          body,
        }),
      ),
    { success: (r) => (r.moderation_status === "suspended" ? "Listing hidden." : "Listing restored.") },
  );

  if (detail.isLoading) return <Skeleton className="h-96" />;
  if (detail.error || !detail.data) return <ErrorNotice error={detail.error} />;
  const d = detail.data;
  const c = d.case;
  const reviewing = c.status === "under_review";

  return (
    <>
      <PageHeader
        title={d.hotel.name}
        description={`${d.hotel.code} · ${label(d.hotel.property_type ?? "property")} · ${d.hotel.country} · account ${label(d.hotel.status)}`}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone={TONES[c.status] ?? "neutral"}>{label(c.status)}</Badge>
            <Badge tone={d.score === 100 ? "good" : "neutral"} title="Internal: share of applicable checks passed">
              Score {d.score}
            </Badge>
          </div>
        }
      />
      <ErrorNotice error={start.error ?? reveal.error ?? listing.error} className="mb-4" />
      {decide ? (
        <div className="mb-6 flex flex-wrap gap-2">
          {c.status === "submitted" ? <Button onClick={() => start.mutate(undefined)}>Start review</Button> : null}
          {reviewing ? <Button onClick={() => setDialog("approve")}>Approve</Button> : null}
          {c.status === "submitted" || reviewing ? (
            <>
              <Button variant="secondary" onClick={() => setDialog("info")}>
                Ask for more information
              </Button>
              <Button variant="danger" onClick={() => setDialog("reject")}>
                Reject
              </Button>
            </>
          ) : null}
          {c.status === "approved" ? (
            <Button variant="danger" onClick={() => setDialog("suspend")}>
              Suspend verification
            </Button>
          ) : null}
          {c.status === "approved" || c.status === "suspended" ? (
            <Button variant="secondary" onClick={() => setDialog("reopen")}>
              Reopen for review
            </Button>
          ) : null}
        </div>
      ) : null}

      <div className="grid gap-6 xl:grid-cols-3">
        <Card className="xl:col-span-2">
          <CardHeader
            title="Checks"
            description={
              reviewing
                ? "Record each check as you complete it. Physical inspection may be not applicable; the public 'inspected' mark appears only when it passes."
                : "Start the review to record checks."
            }
          />
          <ul className="divide-y divide-line">
            {d.checks.map((k) => (
              <CheckRow key={k.code} check={k} hotelId={hotelId} caseId={caseId} editable={decide && reviewing} />
            ))}
          </ul>
        </Card>
        <Card>
          <CardHeader title="Case" />
          <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 px-5 py-4 text-sm">
            <dt className="text-muted">Submitted</dt>
            <dd>{c.submitted_at ? formatDate(c.submitted_at) : "—"}</dd>
            <dt className="text-muted">Reviewer</dt>
            <dd>{c.assigned_to ?? "—"}</dd>
            <dt className="text-muted">Decided</dt>
            <dd>{c.decided_at ? `${formatDate(c.decided_at)} by ${c.decided_by ?? "?"}` : "—"}</dd>
            <dt className="text-muted">Re-verify by</dt>
            <dd>{c.reverify_on ? formatDate(c.reverify_on) : "—"}</dd>
            {c.decision_reason ? (
              <>
                <dt className="text-muted">Reason</dt>
                <dd className="whitespace-pre-line">{c.decision_reason}</dd>
              </>
            ) : null}
            {c.info_requested ? (
              <>
                <dt className="text-muted">Asked for</dt>
                <dd className="whitespace-pre-line">{c.info_requested}</dd>
              </>
            ) : null}
          </dl>
          {moderate ? (
            <div className="border-t border-line px-5 py-4 text-sm">
              <p className="mb-2">
                Listing: <Badge tone={d.listing.moderation_status === "clear" ? "good" : "crit"}>{label(d.listing.moderation_status)}</Badge>{" "}
                {d.listing.published ? "published by the property" : "not published"}
              </p>
              {d.listing.moderation_status === "clear" ? (
                <ModerateButton onHide={(reason) => listing.mutate({ action: "suspend", reason })} />
              ) : (
                <Button variant="secondary" onClick={() => listing.mutate({ action: "restore", reason: null })}>
                  Restore listing
                </Button>
              )}
            </div>
          ) : null}
        </Card>
      </div>

      <div className="mt-6 grid gap-6 xl:grid-cols-2">
        <Card>
          <CardHeader title="Business" />
          <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 px-5 py-4 text-sm">
            <Row k="Registered name" v={d.business.registered_name} />
            <Row k="Trading name" v={d.business.trading_name} />
            <Row k="Type" v={d.business.business_type ? label(d.business.business_type) : null} />
            <Row k="Registration number" v={d.business.registration_number} />
            <Row k="Tax number" v={d.business.tax_number} />
            <Row k="Email" v={d.business.business_email} />
            <Row k="Phone" v={d.business.business_phone} />
            <Row k="Representative" v={d.business.rep_name ? `${d.business.rep_name}, ${d.business.rep_position ?? ""}` : null} />
            <Row k="Representative contact" v={[d.business.rep_email, d.business.rep_phone].filter(Boolean).join(" · ") || null} />
            <dt className="text-muted">ID number</dt>
            <dd>
              {idNumber ?? (d.business.has_rep_id_number ? (
                decide ? (
                  <button type="button" className="text-brand hover:underline" onClick={() => reveal.mutate(undefined)}>
                    Show (recorded in the audit log)
                  </button>
                ) : (
                  "Given"
                )
              ) : (
                "Not given"
              ))}
            </dd>
          </dl>
        </Card>
        <Card>
          <CardHeader title="Property" />
          <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 px-5 py-4 text-sm">
            <Row
              k="Address"
              v={[d.hotel.address.line1, d.hotel.address.line2, d.hotel.address.city, d.hotel.address.region ?? d.hotel.address.province]
                .filter(Boolean)
                .join(", ") || null}
            />
            <Row
              k="Map position"
              v={d.listing.latitude != null ? `${d.listing.latitude}, ${d.listing.longitude}` : null}
              href={d.listing.latitude != null ? `https://www.openstreetmap.org/?mlat=${d.listing.latitude}&mlon=${d.listing.longitude}#map=16/${d.listing.latitude}/${d.listing.longitude}` : undefined}
            />
            <Row k="Phone" v={d.hotel.phone} />
            <Row k="Email" v={d.hotel.email} />
            <Row k="Website" v={d.hotel.website} href={d.hotel.website ?? undefined} />
            <Row k="Rooms" v={d.hotel.room_count?.toString() ?? null} />
            <Row k="Headline" v={d.listing.headline} />
            <Row k="Description" v={d.listing.description} />
            <Row k="Check-in / out" v={`${d.listing.check_in_from?.slice(0, 5) ?? "?"} / ${d.listing.check_out_until?.slice(0, 5) ?? "?"}`} />
          </dl>
        </Card>
      </div>

      <Card className="mt-6">
        <CardHeader title="Documents" description="Open each file, compare it with the details above and accept or reject it." />
        <ul className="divide-y divide-line">
          {d.documents.length === 0 ? <li className="px-5 py-4 text-sm text-muted">No documents uploaded.</li> : null}
          {d.documents.map((doc) => (
            <DocumentRow key={doc.id} doc={doc} hotelId={hotelId} requirements={d.requirements} editable={decide} />
          ))}
        </ul>
      </Card>

      <div className="mt-6 grid gap-6 xl:grid-cols-2">
        <Card>
          <CardHeader title="Room types" />
          <ul className="divide-y divide-line text-sm">
            {d.room_types.map((rt) => (
              <li key={rt.id} className="px-5 py-3">
                <span className="font-medium">{rt.name}</span> {rt.listed ? <Badge tone="info">Listed</Badge> : null}
                <div className="text-muted">
                  {rt.max_adults ?? rt.capacity} adults, {rt.max_children} children · {rt.description ?? "no description"}
                </div>
              </li>
            ))}
          </ul>
        </Card>
        <Card>
          <CardHeader title="Photos" />
          <ul className="grid grid-cols-3 gap-2 px-5 py-4">
            {d.images.map((i) =>
              i.url ? (
                <li key={i.id}>
                  <img src={i.url} alt={i.caption ?? i.area} className="aspect-[4/3] w-full rounded object-cover" />
                </li>
              ) : (
                <li key={i.id} className="flex aspect-[4/3] items-center justify-center rounded bg-surface-2 text-xs text-muted">
                  {i.refused ? "Refused" : "Processing"}
                </li>
              ),
            )}
          </ul>
        </Card>
      </div>

      <Card className="mt-6 mb-8">
        <CardHeader title="History" description="Every step, who took it and when." />
        <ol className="divide-y divide-line text-sm">
          {d.events.map((e, n) => (
            <li key={n} className="flex flex-wrap gap-x-3 px-5 py-2">
              <span className="tabular-nums text-muted">
                {formatDate(e.at)} {formatTime(e.at)}
              </span>
              <span className="font-medium">{label(e.action)}</span>
              <span className="text-muted">{e.actor ?? label(e.actor_kind)}</span>
              {e.note ? <span className="w-full whitespace-pre-line text-muted">{e.note}</span> : null}
            </li>
          ))}
        </ol>
      </Card>

      {dialog ? <DecisionDialog kind={dialog} hotelId={hotelId} caseId={caseId} onClose={() => setDialog(null)} /> : null}
    </>
  );
}

function Row({ k, v, href }: { k: string; v: string | null | undefined; href?: string }) {
  return (
    <>
      <dt className="text-muted">{k}</dt>
      <dd className="whitespace-pre-line break-words">
        {v ? (
          href ? (
            <a className="text-brand hover:underline" href={href} target="_blank" rel="noopener noreferrer">
              {v}
            </a>
          ) : (
            v
          )
        ) : (
          <span className="text-muted">—</span>
        )}
      </dd>
    </>
  );
}

function ModerateButton({ onHide }: { onHide: (reason: string) => void }) {
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  return (
    <>
      <Button variant="danger" onClick={() => setOpen(true)}>
        Hide listing
      </Button>
      {open ? (
        <Dialog open title="Hide this listing" onClose={() => setOpen(false)}>
          <form
            className="grid gap-4"
            onSubmit={(e) => {
              e.preventDefault();
              onHide(reason.trim());
              setOpen(false);
            }}
          >
            <Field label="Reason (sent to the property)">
              {(p) => <Textarea {...p} rows={3} required minLength={3} value={reason} onChange={(e) => setReason(e.target.value)} />}
            </Field>
            <Button type="submit" variant="danger">
              Hide listing
            </Button>
          </form>
        </Dialog>
      ) : null}
    </>
  );
}

function CheckRow({
  check,
  hotelId,
  caseId,
  editable,
}: {
  check: Detail["checks"][number];
  hotelId: string;
  caseId: string;
  editable: boolean;
}) {
  const { api } = useSession();
  const [note, setNote] = useState(check.note ?? "");
  const set = useAction(
    (status: CheckStatus) =>
      ok(
        api.PUT("/api/v1/admin/verification/{hotel_id}/cases/{case_id}/checks/{code}", {
          params: { path: { hotel_id: hotelId, case_id: caseId, code: check.code as never } },
          body: { status, note: note.trim() || null },
        }),
      ),
    { success: (r) => `${check.label}: ${label(r.status)}.` },
  );
  const naAllowed = check.code === "physical_inspection" || check.code === "operating_authority";
  return (
    <li className="px-5 py-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <span className="font-medium">{check.label}</span>{" "}
          <Badge tone={TONES[check.status] ?? "neutral"}>{label(check.status)}</Badge>
          {check.checked_by ? (
            <span className="ml-2 text-xs text-muted">
              {check.checked_by}, {check.checked_at ? formatDate(check.checked_at) : ""}
            </span>
          ) : null}
        </div>
        {editable ? (
          <div className="flex flex-wrap gap-1">
            <Button size="sm" variant="secondary" onClick={() => set.mutate("passed")}>
              Pass
            </Button>
            <Button size="sm" variant="secondary" onClick={() => set.mutate("failed")}>
              Fail
            </Button>
            {naAllowed ? (
              <Button size="sm" variant="ghost" onClick={() => set.mutate("not_applicable")}>
                Not applicable
              </Button>
            ) : null}
          </div>
        ) : null}
      </div>
      {editable ? (
        <Input
          aria-label={`${check.label}: note`}
          placeholder="Note (required when a check fails)"
          className="mt-2"
          value={note}
          onChange={(e) => setNote(e.target.value)}
        />
      ) : check.note ? (
        <p className="mt-1 text-sm text-muted">{check.note}</p>
      ) : null}
      <ErrorNotice error={set.error} className="mt-2" />
    </li>
  );
}

function DocumentRow({
  doc,
  hotelId,
  requirements,
  editable,
}: {
  doc: Detail["documents"][number];
  hotelId: string;
  requirements: Detail["requirements"];
  editable: boolean;
}) {
  const { api } = useSession();
  const [note, setNote] = useState(doc.review_note ?? "");
  const [expires, setExpires] = useState(doc.expires_on ?? "");
  const open = useAction(
    () =>
      ok(
        api.GET("/api/v1/admin/verification/{hotel_id}/documents/{document_id}/download", {
          params: { path: { hotel_id: hotelId, document_id: doc.id } },
        }),
      ),
    { onDone: (r) => window.open(r.url, "_blank", "noopener") },
  );
  const review = useAction(
    (decision: "accepted" | "rejected") =>
      ok(
        api.POST("/api/v1/admin/verification/{hotel_id}/documents/{document_id}/review", {
          params: { path: { hotel_id: hotelId, document_id: doc.id } },
          body: { decision, note: note.trim() || null, expires_on: expires || null },
        }),
      ),
    { success: (r) => `Document ${label(r.review_status).toLowerCase()}.` },
  );
  const req = requirements.find((r) => r.kind === doc.kind);
  return (
    <li className={`px-5 py-3 ${doc.current ? "" : "opacity-60"}`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <span className="font-medium">{req?.label ?? label(doc.kind)}</span> {req?.required ? <Badge tone="info">Required</Badge> : null}{" "}
          <Badge tone={TONES[doc.review_status] ?? "neutral"}>{label(doc.review_status)}</Badge>
          {!doc.current ? <Badge tone="neutral">Replaced</Badge> : null}
          {doc.scan_status === "not_scanned" ? (
            <Badge tone="warn" title="No malware scanner is connected yet">
              Not scanned
            </Badge>
          ) : null}
          <div className="text-xs text-muted">
            {doc.file_name} · {doc.size_bytes ? `${Math.ceil(doc.size_bytes / 1024)} KB` : "?"} · uploaded {formatDate(doc.created_at)}
            {doc.reviewed_by ? ` · reviewed by ${doc.reviewed_by}` : ""}
          </div>
        </div>
        <Button size="sm" variant="secondary" onClick={() => open.mutate(undefined)} disabled={doc.state !== "uploaded"}>
          Open
        </Button>
      </div>
      {editable && doc.current && doc.state === "uploaded" ? (
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <Input aria-label="Note" placeholder="Note (required to reject)" value={note} onChange={(e) => setNote(e.target.value)} className="min-w-60 flex-1" />
          <Input type="date" aria-label="Valid until" title="Valid until" value={expires} onChange={(e) => setExpires(e.target.value)} className="w-auto" />
          <Button size="sm" onClick={() => review.mutate("accepted")}>
            Accept
          </Button>
          <Button size="sm" variant="danger" onClick={() => review.mutate("rejected")}>
            Reject
          </Button>
        </div>
      ) : null}
      <ErrorNotice error={open.error ?? review.error} className="mt-2" />
    </li>
  );
}

const DIALOGS = {
  approve: { title: "Approve this property", field: "Note (optional)", button: "Approve", required: false },
  reject: { title: "Reject this application", field: "Reason (sent to the property)", button: "Reject", required: true },
  info: { title: "Ask for more information", field: "What the property must send or fix", button: "Send request", required: true },
  suspend: { title: "Suspend verification", field: "Reason (sent to the property)", button: "Suspend", required: true },
  reopen: { title: "Reopen for review", field: "Why it needs another review", button: "Reopen", required: true },
} as const;

function DecisionDialog({
  kind,
  hotelId,
  caseId,
  onClose,
}: {
  kind: keyof typeof DIALOGS;
  hotelId: string;
  caseId: string;
  onClose: () => void;
}) {
  const { api } = useSession();
  const [text, setText] = useState("");
  const [reverify, setReverify] = useState("");
  const cfg = DIALOGS[kind];
  const path = { params: { path: { hotel_id: hotelId, case_id: caseId } } };
  const act = useAction(
    () => {
      const reason = { reason: text.trim() };
      switch (kind) {
        case "approve":
          return ok(
            api.POST("/api/v1/admin/verification/{hotel_id}/cases/{case_id}/approve", {
              ...path,
              body: { note: text.trim() || null, reverify_on: reverify || null },
            }),
          );
        case "reject":
          return ok(api.POST("/api/v1/admin/verification/{hotel_id}/cases/{case_id}/reject", { ...path, body: reason }));
        case "info":
          return ok(api.POST("/api/v1/admin/verification/{hotel_id}/cases/{case_id}/request-info", { ...path, body: reason }));
        case "suspend":
          return ok(api.POST("/api/v1/admin/verification/{hotel_id}/cases/{case_id}/suspend", { ...path, body: reason }));
        case "reopen":
          return ok(api.POST("/api/v1/admin/verification/{hotel_id}/cases/{case_id}/reopen", { ...path, body: reason }));
      }
    },
    { success: (r) => `Case is now ${label(r.status).toLowerCase()}.`, onDone: onClose },
  );
  return (
    <Dialog open title={cfg.title} onClose={onClose}>
      <form
        className="grid gap-4"
        onSubmit={(e) => {
          e.preventDefault();
          act.mutate(undefined);
        }}
      >
        <Field label={cfg.field}>
          {(p) => (
            <Textarea {...p} rows={4} required={cfg.required} minLength={cfg.required ? 3 : undefined} value={text} onChange={(e) => setText(e.target.value)} />
          )}
        </Field>
        {kind === "approve" ? (
          <Field label="Re-verify by" hint="Leave empty for one year from today.">
            {(p) => <Input {...p} type="date" value={reverify} onChange={(e) => setReverify(e.target.value)} />}
          </Field>
        ) : null}
        <ErrorNotice error={act.error} />
        <Button type="submit" variant={kind === "approve" ? "primary" : kind === "info" || kind === "reopen" ? "secondary" : "danger"} disabled={act.isPending}>
          {cfg.button}
        </Button>
      </form>
    </Dialog>
  );
}
