"use client";

import { type components, formatMoney, ok } from "@diyneco/api-client";
import {
  Badge,
  Button,
  Card,
  CardHeader,
  EmptyState,
  ErrorNotice,
  Field,
  Input,
  PageHeader,
  Select,
  Skeleton,
  Textarea,
} from "@diyneco/shared-ui";
import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { useAction } from "../common";
import { useSession } from "../session";

// The property's marketplace listing and its verification (D99). The hotel describes the
// property, lists room types and photos, uploads the documents Diyneco asks for, and submits.
// Diyneco reviews; once verified the hotel can publish. Every figure and status comes from /listing.

type Overview = components["schemas"]["ListingOverview"];
type Business = components["schemas"]["BusinessIn"];
type BusinessType = Business["business_type"];
type DocKind = components["schemas"]["DocumentStart"]["kind"];
type Area = components["schemas"]["ImageStart"]["area"];
type RoomType = components["schemas"]["RoomTypeOut"];
type Tone = "neutral" | "info" | "good" | "warn" | "crit" | "teal";

const CASE_TONES: Record<string, Tone> = {
  draft: "neutral",
  submitted: "info",
  under_review: "info",
  more_info_required: "warn",
  approved: "good",
  rejected: "crit",
  suspended: "crit",
  expired: "warn",
};
const BUSINESS_TYPES: Record<BusinessType, string> = {
  sole_proprietor: "Sole proprietor",
  partnership: "Partnership",
  private_company: "Private company (Pty) Ltd",
  public_company: "Public company",
  close_corporation: "Close corporation (CC)",
  trust: "Trust",
  non_profit: "Non-profit company",
  state_owned: "State-owned",
  other: "Other",
};
const AREAS: Record<Area, string> = {
  property: "Property",
  room: "Room",
  bathroom: "Bathroom",
  dining: "Dining",
  pool: "Pool",
  outside: "Outside",
  reception: "Reception",
  facilities: "Facilities",
  view: "View",
  other: "Other",
};
const DOC_TYPES = ["application/pdf", "image/jpeg", "image/png", "image/webp"];
const PHOTO_TYPES = ["image/jpeg", "image/webp"];
const MAX_BYTES = 10 * 1024 * 1024;

export function Listing() {
  const { api } = useSession();
  const overview = useQuery({ queryKey: ["listing"], queryFn: () => ok(api.GET("/api/v1/listing")) });
  const submit = useAction(() => ok(api.POST("/api/v1/listing/verification/submit")), {
    success: "Sent to Diyneco for verification. We'll email you when it has been reviewed.",
  });
  const publish = useAction((published: boolean) => ok(api.POST("/api/v1/listing/publish", { body: { published } })), {
    success: (r) => (r.published ? "Published. Your property appears in the marketplace." : "Unpublished."),
  });

  if (overview.isLoading) return <Skeleton className="h-96" />;
  if (overview.error || !overview.data) return <ErrorNotice error={overview.error} />;
  const o = overview.data;
  const c = o.case;
  const canSubmit = !c || ["draft", "more_info_required", "rejected", "expired"].includes(c.status);
  const missing = o.readiness.filter((r) => !r.done);

  return (
    <>
      <PageHeader
        title="Marketplace listing"
        description="Describe your property, upload the documents Diyneco needs and get verified to sell rooms in the Diyneco marketplace."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {o.live ? <Badge tone="good">Live in the marketplace</Badge> : <Badge tone="neutral">Not in the marketplace</Badge>}
            {c ? <Badge tone={CASE_TONES[c.status] ?? "neutral"}>{c.status_text}</Badge> : null}
          </div>
        }
      />
      <ErrorNotice error={submit.error ?? publish.error} className="mb-4" />

      {c?.status === "more_info_required" && c.info_requested ? (
        <Notice tone="warn" title="Diyneco needs more information">
          {c.info_requested}
        </Notice>
      ) : null}
      {(c?.status === "rejected" || c?.status === "suspended") && c.decision_reason ? (
        <Notice tone="crit" title={c.status === "rejected" ? "Not approved" : "Verification suspended"}>
          {c.decision_reason}
        </Notice>
      ) : null}

      <Card className="mb-6">
        <CardHeader
          title="Verification"
          description="Email confirmation proved your address. Verification proves your business and property, so travellers can trust the Diyneco Verified mark."
          actions={
            c?.status === "approved" ? (
              <Button
                variant={o.listing.published ? "secondary" : "primary"}
                disabled={publish.isPending || o.listing.moderation_status !== "clear"}
                onClick={() => publish.mutate(!o.listing.published)}
              >
                {o.listing.published ? "Unpublish" : "Publish to the marketplace"}
              </Button>
            ) : canSubmit ? (
              <Button disabled={missing.length > 0 || submit.isPending} onClick={() => submit.mutate(undefined)}>
                {c?.status === "more_info_required" ? "Send back to Diyneco" : "Submit for verification"}
              </Button>
            ) : null
          }
        />
        <ul className="grid gap-2 px-5 py-4 md:grid-cols-2">
          {o.readiness.map((r) => (
            <li key={r.code} className="flex items-start gap-2 text-sm">
              <span
                aria-hidden
                className={`mt-0.5 inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-xs ${r.done ? "bg-good/15 text-good" : "bg-surface-2 text-muted"}`}
              >
                {r.done ? "✓" : "•"}
              </span>
              <span className={r.done ? "text-ink" : "text-muted"}>
                <span className="sr-only">{r.done ? "Done: " : "To do: "}</span>
                {r.text}
              </span>
            </li>
          ))}
        </ul>
        {o.listing.moderation_status === "suspended" ? (
          <p className="border-t border-line px-5 py-3 text-sm text-crit">
            Diyneco has hidden this listing: {o.listing.moderation_reason}
          </p>
        ) : null}
        {c?.checks.length ? (
          <div className="flex flex-wrap gap-2 border-t border-line px-5 py-3 text-xs text-muted">
            {c.checks.map((k) => (
              <Badge key={k.code} tone={k.status === "passed" ? "good" : k.status === "failed" ? "crit" : "neutral"}>
                {k.code.replace(/_/g, " ")}: {k.status.replace(/_/g, " ")}
              </Badge>
            ))}
          </div>
        ) : null}
      </Card>

      <div className="grid gap-6 xl:grid-cols-2">
        <BusinessCard business={o.business} />
        <ListingCard listing={o.listing} />
      </div>
      <RoomTypesCard />
      <PhotosCard />
      <DocumentsCard requirements={o.requirements} />
    </>
  );
}

function Notice({ tone, title, children }: { tone: "warn" | "crit"; title: string; children: React.ReactNode }) {
  return (
    <div
      role="status"
      className={`mb-4 rounded-[var(--radius-card)] border px-4 py-3 text-sm ${tone === "warn" ? "border-warn/40 bg-warn/10" : "border-crit/40 bg-crit/10"}`}
    >
      <p className="font-semibold">{title}</p>
      <p className="mt-1 whitespace-pre-line">{children}</p>
    </div>
  );
}

// --- Business ------------------------------------------------------------------------------

function BusinessCard({ business }: { business: Overview["business"] }) {
  const { api } = useSession();
  const empty = (v: string | null | undefined) => v ?? "";
  const [f, setF] = useState({
    registered_name: empty(business.registered_name),
    trading_name: empty(business.trading_name),
    registration_number: empty(business.registration_number),
    business_type: (business.business_type ?? "private_company") as BusinessType,
    tax_number: empty(business.tax_number),
    business_email: empty(business.business_email),
    business_phone: empty(business.business_phone),
    rep_name: empty(business.rep_name),
    rep_position: empty(business.rep_position),
    rep_email: empty(business.rep_email),
    rep_phone: empty(business.rep_phone),
    rep_id_number: "",
  });
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const save = useAction(
    () => {
      const n = (v: string) => v.trim() || null;
      return ok(
        api.PUT("/api/v1/listing/business", {
          body: {
            registered_name: f.registered_name.trim(),
            trading_name: n(f.trading_name),
            registration_number: n(f.registration_number),
            business_type: f.business_type,
            tax_number: n(f.tax_number),
            business_email: n(f.business_email),
            business_phone: n(f.business_phone),
            rep_name: f.rep_name.trim(),
            rep_position: f.rep_position.trim(),
            rep_email: n(f.rep_email),
            rep_phone: n(f.rep_phone),
            rep_id_number: n(f.rep_id_number),
            expected_version: business.version || null,
          },
        }),
      );
    },
    { success: "Business details saved.", onDone: () => setF((x) => ({ ...x, rep_id_number: "" })) },
  );
  const text = (k: keyof typeof f, label: string, hint?: string, type = "text") => (
    <Field label={label} hint={hint}>
      {(p) => <Input {...p} type={type} value={f[k]} onChange={set(k)} />}
    </Field>
  );
  return (
    <Card>
      <CardHeader title="Business" description="The registered business behind the property and the person who represents it." />
      <form
        className="grid gap-4 px-5 py-4 md:grid-cols-2"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate(undefined);
        }}
      >
        {text("registered_name", "Registered name")}
        {text("trading_name", "Trading name")}
        <Field label="Type of business">
          {(p) => (
            <Select {...p} value={f.business_type} onChange={(e) => setF({ ...f, business_type: e.target.value as BusinessType })}>
              {Object.entries(BUSINESS_TYPES).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </Select>
          )}
        </Field>
        {text("registration_number", "Registration number", "CIPC number, e.g. 2019/123456/07")}
        {text("tax_number", "VAT or tax number")}
        {text("business_email", "Business email", undefined, "email")}
        {text("business_phone", "Business phone", "International format, e.g. +27821234567", "tel")}
        <div className="md:col-span-2 mt-2 border-t border-line pt-4 text-sm font-semibold">Representative</div>
        {text("rep_name", "Full name")}
        {text("rep_position", "Position", "e.g. Director, Owner, General Manager")}
        {text("rep_email", "Email", undefined, "email")}
        {text("rep_phone", "Phone", undefined, "tel")}
        {text(
          "rep_id_number",
          business.has_rep_id_number ? "ID or passport number (saved, enter to replace)" : "ID or passport number",
          "Stored encrypted. Only Diyneco's verification team can read it.",
        )}
        <div className="md:col-span-2 flex items-center gap-3">
          <Button type="submit" disabled={save.isPending}>
            Save business details
          </Button>
          <ErrorNotice error={save.error} />
        </div>
      </form>
    </Card>
  );
}

// --- Listing -------------------------------------------------------------------------------

function ListingCard({ listing }: { listing: Overview["listing"] }) {
  const { api } = useSession();
  const hhmm = (t: string | null | undefined) => (t ? t.slice(0, 5) : "");
  const [f, setF] = useState({
    headline: listing.headline ?? "",
    description: listing.description ?? "",
    amenities: listing.amenities.join(", "),
    languages: listing.languages.join(", "),
    check_in_from: hhmm(listing.check_in_from),
    check_in_until: hhmm(listing.check_in_until),
    check_out_until: hhmm(listing.check_out_until),
    house_rules: listing.house_rules ?? "",
    children_allowed: listing.children_allowed,
    pets_allowed: listing.pets_allowed,
    smoking_allowed: listing.smoking_allowed,
    latitude: listing.latitude?.toString() ?? "",
    longitude: listing.longitude?.toString() ?? "",
  });
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const list = (v: string) =>
    v
      .split(",")
      .map((x) => x.trim())
      .filter(Boolean);
  const num = (v: string) => (v.trim() === "" ? null : Number(v));
  const save = useAction(
    () =>
      ok(
        api.PUT("/api/v1/listing/profile", {
          body: {
            headline: f.headline.trim() || null,
            description: f.description.trim() || null,
            amenities: list(f.amenities),
            languages: list(f.languages),
            check_in_from: f.check_in_from || null,
            check_in_until: f.check_in_until || null,
            check_out_until: f.check_out_until || null,
            house_rules: f.house_rules.trim() || null,
            children_allowed: f.children_allowed,
            pets_allowed: f.pets_allowed,
            smoking_allowed: f.smoking_allowed,
            latitude: num(f.latitude),
            longitude: num(f.longitude),
            expected_version: listing.version || null,
          },
        }),
      ),
    { success: "Listing saved." },
  );
  const flag = (k: "children_allowed" | "pets_allowed" | "smoking_allowed", label: string) => (
    <label className="flex items-center gap-2 text-sm">
      <input type="checkbox" checked={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.checked })} />
      {label}
    </label>
  );
  return (
    <Card>
      <CardHeader title="About the property" description="What travellers read on your marketplace page." />
      <form
        className="grid gap-4 px-5 py-4 md:grid-cols-2"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate(undefined);
        }}
      >
        <Field label="Headline" className="md:col-span-2">
          {(p) => <Input {...p} maxLength={120} value={f.headline} onChange={set("headline")} />}
        </Field>
        <Field label="Description" hint="At least 20 characters. Describe the rooms, the setting and what is included." className="md:col-span-2">
          {(p) => <Textarea {...p} rows={6} maxLength={6000} value={f.description} onChange={set("description")} />}
        </Field>
        <Field label="Amenities" hint="Separate with commas: Wi-Fi, Pool, Parking" className="md:col-span-2">
          {(p) => <Input {...p} value={f.amenities} onChange={set("amenities")} />}
        </Field>
        <Field label="Languages spoken" hint="e.g. English, Afrikaans, isiXhosa" className="md:col-span-2">
          {(p) => <Input {...p} value={f.languages} onChange={set("languages")} />}
        </Field>
        <Field label="Check-in from">{(p) => <Input {...p} type="time" value={f.check_in_from} onChange={set("check_in_from")} />}</Field>
        <Field label="Check-in until">{(p) => <Input {...p} type="time" value={f.check_in_until} onChange={set("check_in_until")} />}</Field>
        <Field label="Check-out until">{(p) => <Input {...p} type="time" value={f.check_out_until} onChange={set("check_out_until")} />}</Field>
        <div className="flex flex-col justify-end gap-2">
          {flag("children_allowed", "Children welcome")}
          {flag("pets_allowed", "Pets allowed")}
          {flag("smoking_allowed", "Smoking allowed")}
        </div>
        <Field label="House rules" className="md:col-span-2">
          {(p) => <Textarea {...p} rows={3} maxLength={4000} value={f.house_rules} onChange={set("house_rules")} />}
        </Field>
        <Field label="Latitude" hint="From your map pin, e.g. -34.0363">
          {(p) => <Input {...p} inputMode="decimal" value={f.latitude} onChange={set("latitude")} />}
        </Field>
        <Field label="Longitude" hint="e.g. 23.0471">
          {(p) => <Input {...p} inputMode="decimal" value={f.longitude} onChange={set("longitude")} />}
        </Field>
        <p className="md:col-span-2 text-xs text-muted">The street address comes from Settings.</p>
        <div className="md:col-span-2 flex items-center gap-3">
          <Button type="submit" disabled={save.isPending}>
            Save listing
          </Button>
          <ErrorNotice error={save.error} />
        </div>
      </form>
    </Card>
  );
}

// --- Room types ----------------------------------------------------------------------------

function RoomTypesCard() {
  const { api } = useSession();
  const types = useQuery({ queryKey: ["room-types"], queryFn: () => ok(api.GET("/api/v1/room-types")) });
  return (
    <Card className="mt-6">
      <CardHeader
        title="Rooms you sell"
        description="Choose which room types appear in the marketplace and describe each. Prices and rooms are managed under Rooms."
      />
      <div className="divide-y divide-line">
        {types.isLoading ? <Skeleton className="m-5 h-20" /> : null}
        {types.data?.data.length === 0 ? (
          <EmptyState title="No room types yet" body="Add room types and rooms under Rooms first." />
        ) : null}
        {(types.data?.data ?? []).map((t) => (
          <RoomTypeRow key={`${t.id}-${t.version}`} type={t} />
        ))}
      </div>
    </Card>
  );
}

function RoomTypeRow({ type }: { type: RoomType }) {
  const { api } = useSession();
  const [f, setF] = useState({
    description: type.description ?? "",
    max_adults: String(type.max_adults ?? type.capacity),
    max_children: String(type.max_children ?? 0),
    size_m2: type.size_m2 ? String(type.size_m2) : "",
    beds: (type.beds ?? []).map((b) => `${b.count} ${b.kind.replace("_", " ")}`).join(", "),
    listed: type.listed ?? false,
  });
  const parseBeds = (v: string) =>
    v
      .split(",")
      .map((x) => x.trim().toLowerCase())
      .filter(Boolean)
      .map((x) => {
        const m = /^(\d+)\s+(.+)$/.exec(x);
        const kind = (m?.[2] ?? x).replace(/\s+/g, "_").replace(/s$/, "");
        return { kind, count: m ? Number(m[1]) : 1 };
      }) as RoomType["beds"];
  const save = useAction(
    () =>
      ok(
        api.PATCH("/api/v1/room-types/{room_type_id}", {
          params: { path: { room_type_id: type.id }, header: { "If-Match": `"${type.version}"` } as never },
          body: {
            description: f.description.trim() || null,
            max_adults: Number(f.max_adults),
            max_children: Number(f.max_children),
            size_m2: f.size_m2 ? Number(f.size_m2) : null,
            beds: parseBeds(f.beds),
            listed: f.listed,
          },
        }),
      ),
    { success: `${type.name} saved.` },
  );
  return (
    <form
      className="grid gap-3 px-5 py-4 md:grid-cols-6"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate(undefined);
      }}
    >
      <div className="md:col-span-6 flex flex-wrap items-center justify-between gap-2">
        <p className="font-semibold">
          {type.name} <span className="font-normal text-muted">· from {formatMoney(type.base_rate)} a night · sleeps {type.capacity}</span>
        </p>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={f.listed} onChange={(e) => setF({ ...f, listed: e.target.checked })} />
          Sell in the marketplace
        </label>
      </div>
      <Field label="Description" className="md:col-span-6">
        {(p) => <Textarea {...p} rows={2} maxLength={2000} value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} />}
      </Field>
      <Field label="Adults">
        {(p) => <Input {...p} type="number" min={1} max={type.capacity} value={f.max_adults} onChange={(e) => setF({ ...f, max_adults: e.target.value })} />}
      </Field>
      <Field label="Children">
        {(p) => <Input {...p} type="number" min={0} max={20} value={f.max_children} onChange={(e) => setF({ ...f, max_children: e.target.value })} />}
      </Field>
      <Field label="Size (m²)">
        {(p) => <Input {...p} type="number" min={4} max={2000} value={f.size_m2} onChange={(e) => setF({ ...f, size_m2: e.target.value })} />}
      </Field>
      <Field label="Beds" hint="e.g. 1 queen, 2 single" className="md:col-span-2">
        {(p) => <Input {...p} value={f.beds} onChange={(e) => setF({ ...f, beds: e.target.value })} />}
      </Field>
      <div className="flex items-end">
        <Button type="submit" variant="secondary" disabled={save.isPending}>
          Save
        </Button>
      </div>
      <ErrorNotice error={save.error} className="md:col-span-6" />
    </form>
  );
}

// --- Photos --------------------------------------------------------------------------------

function PhotosCard() {
  const { api } = useSession();
  const [area, setArea] = useState<Area>("property");
  const [problem, setProblem] = useState<string | null>(null);
  const images = useQuery({
    queryKey: ["listing-images"],
    queryFn: () => ok(api.GET("/api/v1/listing/images")),
    // New photos are resized by the worker within a minute; look again until they are ready.
    refetchInterval: (q) => (q.state.data?.data.some((i) => !i.processed && !i.refused) ? 15_000 : false),
  });
  const upload = useAction(
    async (files: File[]) => {
      for (const file of files) {
        const target = await ok(
          api.POST("/api/v1/listing/images", { body: { content_type: file.type, size_bytes: file.size, area } }),
        );
        const res = await fetch(target.upload_url, { method: target.method, headers: target.headers, body: file });
        if (!res.ok) throw new Error(`${file.name} could not be uploaded. Try again.`);
      }
      return files.length;
    },
    { success: (n) => `${n} photo${n === 1 ? "" : "s"} uploaded. They appear here once processed (about a minute).` },
  );
  const remove = useAction(
    (id: string) => ok(api.DELETE("/api/v1/listing/images/{image_id}", { params: { path: { image_id: id } } })),
    { success: "Photo removed." },
  );
  return (
    <Card className="mt-6">
      <CardHeader
        title="Photos"
        description="At least 3 photos. JPEG or WebP, up to 10 MB each. Location data is removed from every photo."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Select aria-label="Area of the property" value={area} onChange={(e) => setArea(e.target.value as Area)} className="w-auto">
              {Object.entries(AREAS).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </Select>
            <label className="inline-flex cursor-pointer items-center rounded-full bg-brand px-4 py-2 text-sm font-medium text-white">
              Add photos
              <input
                type="file"
                accept={PHOTO_TYPES.join(",")}
                multiple
                className="sr-only"
                onChange={(e) => {
                  const files = Array.from(e.target.files ?? []);
                  e.target.value = "";
                  const bad = files.find((f) => !PHOTO_TYPES.includes(f.type) || f.size > MAX_BYTES);
                  if (bad) {
                    setProblem(`${bad.name}: choose a JPEG or WebP photo of 10 MB or less.`);
                    return;
                  }
                  setProblem(null);
                  if (files.length) upload.mutate(files);
                }}
              />
            </label>
          </div>
        }
      />
      <div className="px-5 py-4">
        {problem ? <p className="mb-3 text-sm text-crit">{problem}</p> : null}
        <ErrorNotice error={upload.error ?? remove.error} className="mb-3" />
        {upload.isPending ? <p className="mb-3 text-sm text-muted">Uploading…</p> : null}
        {images.data?.data.length === 0 ? <p className="text-sm text-muted">No photos yet.</p> : null}
        <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
          {(images.data?.data ?? []).map((i) => (
            <li key={i.id} className="overflow-hidden rounded-lg border border-line">
              {i.url ? (
                <img src={i.url} alt={i.caption ?? AREAS[i.area as Area] ?? ""} className="aspect-[4/3] w-full object-cover" />
              ) : (
                <div className="flex aspect-[4/3] items-center justify-center bg-surface-2 p-2 text-center text-xs text-muted">
                  {i.refused ? "Not a usable photo: remove it and try another." : "Processing…"}
                </div>
              )}
              <div className="flex items-center justify-between gap-2 px-2 py-1.5 text-xs">
                <span>{AREAS[i.area as Area] ?? i.area}</span>
                <button type="button" className="text-crit hover:underline" onClick={() => remove.mutate(i.id)}>
                  Remove
                </button>
              </div>
            </li>
          ))}
        </ul>
      </div>
    </Card>
  );
}

// --- Documents -----------------------------------------------------------------------------

function DocumentsCard({ requirements }: { requirements: Overview["requirements"] }) {
  return (
    <Card className="mt-6 mb-8">
      <CardHeader
        title="Verification documents"
        description="PDF or photo, up to 10 MB. Documents are private: only you and Diyneco's verification team can open them."
      />
      <ul className="divide-y divide-line">
        {requirements.map((r) => (
          <DocumentRow key={r.kind} req={r} />
        ))}
      </ul>
    </Card>
  );
}

const REVIEW: Record<string, { label: string; tone: Tone }> = {
  pending: { label: "Waiting for review", tone: "info" },
  accepted: { label: "Accepted", tone: "good" },
  rejected: { label: "Not accepted", tone: "crit" },
};

function DocumentRow({ req }: { req: Overview["requirements"][number] }) {
  const { api } = useSession();
  const [problem, setProblem] = useState<string | null>(null);
  const [expires, setExpires] = useState("");
  useEffect(() => setExpires(req.document?.expires_on ?? ""), [req.document?.expires_on]);
  const upload = useAction(
    async (file: File) => {
      const start = await ok(
        api.POST("/api/v1/listing/documents", {
          body: {
            kind: req.kind as DocKind,
            file_name: file.name.slice(0, 200),
            content_type: file.type,
            size_bytes: file.size,
            expires_on: expires || null,
          },
        }),
      );
      const res = await fetch(start.upload_url, { method: start.method, headers: start.headers, body: file });
      if (!res.ok) throw new Error("The file could not be uploaded. Try again.");
      return ok(
        api.POST("/api/v1/listing/documents/{document_id}/confirm", {
          params: { path: { document_id: start.document.id } },
        }),
      );
    },
    { success: `${req.label}: uploaded.` },
  );
  const open = useAction(
    (id: string) =>
      ok(api.GET("/api/v1/listing/documents/{document_id}/download", { params: { path: { document_id: id } } })),
    { onDone: (r) => window.open(r.url, "_blank", "noopener") },
  );
  const d = req.document;
  return (
    <li className="flex flex-wrap items-center justify-between gap-3 px-5 py-4">
      <div className="min-w-0 flex-1">
        <p className="font-medium">
          {req.label} {req.required ? null : <span className="text-xs font-normal text-muted">(optional)</span>}
        </p>
        {req.help ? <p className="text-xs text-muted">{req.help}</p> : null}
        {d ? (
          <p className="mt-1 flex flex-wrap items-center gap-2 text-xs">
            <button type="button" className="text-brand hover:underline" onClick={() => open.mutate(d.id)}>
              {d.file_name}
            </button>
            <Badge tone={REVIEW[d.review_status]?.tone ?? "neutral"}>{REVIEW[d.review_status]?.label ?? d.review_status}</Badge>
            {d.expires_on ? <span className="text-muted">valid until {d.expires_on}</span> : null}
            {d.review_note ? <span className="text-crit">{d.review_note}</span> : null}
          </p>
        ) : null}
        {problem ? <p className="mt-1 text-xs text-crit">{problem}</p> : null}
        <ErrorNotice error={upload.error ?? open.error} className="mt-2" />
      </div>
      <div className="flex items-center gap-2">
        <Input
          type="date"
          aria-label={`${req.label}: valid until (optional)`}
          title="Valid until (optional)"
          value={expires}
          onChange={(e) => setExpires(e.target.value)}
          className="w-auto"
        />
        <label className="inline-flex cursor-pointer items-center rounded-full border border-line px-4 py-2 text-sm font-medium">
          {upload.isPending ? "Uploading…" : d ? "Replace" : "Upload"}
          <input
            type="file"
            accept={DOC_TYPES.join(",")}
            className="sr-only"
            disabled={upload.isPending}
            onChange={(e) => {
              const file = e.target.files?.[0];
              e.target.value = "";
              if (!file) return;
              if (!DOC_TYPES.includes(file.type) || file.size > MAX_BYTES) {
                setProblem("Choose a PDF, JPEG, PNG or WebP file of 10 MB or less.");
                return;
              }
              setProblem(null);
              upload.mutate(file);
            }}
          />
        </label>
      </div>
    </li>
  );
}
