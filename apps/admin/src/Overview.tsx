"use client";

import { formatMoney, ok } from "@diyneco/api-client";
import {
  BarList,
  Card,
  CardHeader,
  ColumnChart,
  EmptyState,
  ErrorNotice,
  FunnelBars,
  Icon,
  type IconName,
  PageHeader,
  Skeleton,
  Sparkline,
  StatTile,
} from "@diyneco/shared-ui";
import { Flag } from "@diyneco/shared-ui/countries";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";

import { isoDay, label } from "./common";
import { NAV } from "./nav";
import { useSession } from "./session";

// The first screen. It is built from what the person may read: without platform figures it is
// a clear way into their own screens, never an error.

export function Overview() {
  const { state, can } = useSession();
  const name = state.status === "signed-in" ? (state.me.user?.name.split(" ")[0] ?? "") : "";
  const hour = new Date().getHours();
  return (
    <>
      <PageHeader
        title={`Good ${hour < 12 ? "morning" : hour < 18 ? "afternoon" : "evening"}${name ? `, ${name}` : ""}`}
        description={new Date().toLocaleDateString("en-ZA", { weekday: "long", day: "numeric", month: "long", year: "numeric" })}
      />
      <div className="flex flex-col gap-6">
        {can("platform.metrics") ? <Figures /> : <Workspace />}
      </div>
    </>
  );
}

function shortDay(day: string): string {
  return new Date(`${day}T12:00:00Z`).toLocaleDateString("en-ZA", { day: "numeric", month: "short" });
}

function Figures() {
  const { api, can } = useSession();
  const metrics = useQuery({ queryKey: ["metrics"], queryFn: () => ok(api.GET("/api/v1/admin/metrics")), refetchInterval: 60_000 });
  const analytics = useQuery({
    queryKey: ["analytics"],
    queryFn: () => ok(api.GET("/api/v1/admin/analytics", { params: { query: { days: 30 } } })),
  });
  const insights = useQuery({
    queryKey: ["insights", 30],
    queryFn: () => ok(api.GET("/api/v1/admin/insights", { params: { query: { since: isoDay(-29), until: isoDay() } } })),
  });
  const billing = useQuery({
    queryKey: ["billing-summary", isoDay(-29), isoDay()],
    queryFn: () => ok(api.GET("/api/v1/admin/billing/summary", { params: { query: { from: isoDay(-29), to: isoDay() } } })),
    enabled: can("platform.billing.read"),
  });
  const m = metrics.data;
  const days = analytics.data?.days ?? [];
  if (metrics.error) return <ErrorNotice error={metrics.error} />;
  if (!m) return <Skeleton className="h-36" />;

  const attention: { icon: IconName; text: string; href: string }[] = [];
  const say = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;
  if (m.pending_hotels) attention.push({ icon: "building", text: say(m.pending_hotels, "hotel is waiting for approval", "hotels are waiting for approval"), href: "/hotels" });
  if (billing.data?.past_due) attention.push({ icon: "receipt", text: say(billing.data.past_due, "subscription is past due", "subscriptions are past due"), href: "/billing" });
  if (billing.data?.failed_payments) attention.push({ icon: "card", text: say(billing.data.failed_payments, "payment failed in 30 days", "payments failed in 30 days"), href: "/billing" });
  if (m.suspended_hotels) attention.push({ icon: "shield", text: say(m.suspended_hotels, "hotel is suspended", "hotels are suspended"), href: "/hotels" });

  return (
    <>
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatTile
          icon="building"
          label="Hotels"
          value={m.hotels}
          hint={`${m.active_hotels} active · ${m.pending_hotels} waiting · ${m.suspended_hotels} suspended`}
          trend={<Sparkline values={days.map((d) => d.new_hotels)} />}
        />
        <StatTile
          icon="trend"
          label="Monthly recurring revenue"
          value={m.mrr.length ? m.mrr.map(formatMoney).join(" · ") : "–"}
          hint={
            m.mrr.length ? `${m.active_subscriptions} active subscriptions · churn ${(m.churn_bp / 100).toFixed(1)}%` : m.active_subscriptions ? `${m.active_subscriptions} active, nothing billed yet` : "No paying hotels yet"}
        />
        <StatTile
          icon="receipt"
          label="Orders today"
          value={m.orders_today.toLocaleString()}
          hint={`${m.orders_this_month.toLocaleString()} this month`}
          trend={<Sparkline values={days.map((d) => d.orders)} />}
        />
        <StatTile
          icon="bed"
          label="Guests in house"
          value={m.active_stays.toLocaleString()}
          hint={`${m.rooms.toLocaleString()} rooms · ${m.connected_devices} devices online`}
          trend={<Sparkline values={days.map((d) => d.checkins)} />}
        />
      </div>

      {attention.length ? (
        <Card>
          <CardHeader title="Needs attention" />
          <ul className="grid gap-px overflow-hidden rounded-b-[var(--radius-card)] bg-line sm:grid-cols-2">
            {attention.map((a) => (
              <li key={a.text} className="bg-surface last:odd:sm:col-span-2">
                <Link href={a.href} className="flex items-center gap-3 px-5 py-4 text-sm font-medium text-ink hover:bg-surface-2">
                  <span className="flex size-9 shrink-0 items-center justify-center rounded-xl bg-warn-bg text-warn">
                    <Icon name={a.icon} className="size-[18px]" />
                  </span>
                  {a.text}
                  <Icon name="chevronRight" className="ml-auto size-4 text-muted" />
                </Link>
              </li>
            ))}
          </ul>
        </Card>
      ) : null}

      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader title="Orders per day" description="Last 30 days, all hotels" />
          <div className="p-5">
            {analytics.isLoading ? (
              <Skeleton className="h-52" />
            ) : (
              <ColumnChart
                title="Orders per day for the last 30 days"
                height={290}
                points={days.map((d) => ({
                  label: shortDay(d.day),
                  value: d.orders,
                  tooltip: `${shortDay(d.day)}: ${d.orders} orders, ${d.checkins} check-ins`,
                }))}
              />
            )}
          </div>
        </Card>
        <Card>
          <CardHeader title="From signup to daily use" description="Hotels that signed up in 30 days" />
          <div className="p-5">
            {insights.data ? <FunnelBars steps={insights.data.funnel.map((f) => ({ label: f.label, value: f.hotels }))} /> : <Skeleton className="h-52" />}
          </div>
        </Card>
        <Card className="lg:col-span-2">
          <CardHeader title="New hotels per day" description="Last 30 days" />
          <div className="p-5">
            {analytics.isLoading ? (
              <Skeleton className="h-52" />
            ) : (
              <ColumnChart
                title="New hotels per day for the last 30 days"
                points={days.map((d) => ({ label: shortDay(d.day), value: d.new_hotels, tooltip: `${shortDay(d.day)}: ${d.new_hotels} new ${d.new_hotels === 1 ? "hotel" : "hotels"}` }))}
              />
            )}
          </div>
        </Card>
        <Card>
          <CardHeader title="Hotels by country" description="All hotels, largest first" />
          <div className="p-5">
            {insights.data ? (
              <BarList
                empty="No hotels yet."
                rows={[...insights.data.by_country]
                  .sort((a, b) => b.hotels - a.hotels)
                  .slice(0, 6)
                  .map((c) => ({
                    key: c.key,
                    label: (
                      <>
                        <Flag code={c.key} /> {c.label}
                      </>
                    ),
                    value: c.hotels,
                    display: c.hotels,
                    detail: `${c.rooms.toLocaleString()} rooms · ${c.paying} paying`,
                  }))}
              />
            ) : (
              <Skeleton className="h-52" />
            )}
          </div>
        </Card>
      </div>
      <Activity />
    </>
  );
}

/** For people without platform figures: everything they may open and what it is for. */
function Workspace() {
  const { can } = useSession();
  const items = NAV.flatMap((g) => g.items).filter((n) => n.href !== "/" && n.perm && can(n.perm));
  if (!items.length) return <EmptyState title="Nothing assigned yet" body="Ask the owner to give your account a role." />;
  return (
    <section aria-labelledby="workspace">
      <h2 id="workspace" className="mb-3 font-display text-base font-semibold text-ink">
        Your work
      </h2>
      <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {items.map((n) => (
          <li key={n.href}>
            <Link href={n.href} className="flex h-full items-start gap-3 rounded-[var(--radius-card)] border border-line bg-surface p-4 transition hover:border-blue/50 hover:shadow-card">
              <span className="flex size-9 shrink-0 items-center justify-center rounded-xl bg-tint text-blue">
                <Icon name={n.icon} className="size-[18px]" />
              </span>
              <span className="min-w-0">
                <span className="block text-sm font-semibold text-ink">{n.label}</span>
                <span className="mt-0.5 block text-xs text-muted">{n.about}</span>
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}

const EVENT_TEXT: Record<string, string> = {
  TENANT_CREATED: "signed up",
  TENANT_APPROVED: "was approved",
  TENANT_SUSPENDED: "was suspended",
  TENANT_REACTIVATED: "was reactivated",
  SUBSCRIPTION_CHANGE_REQUESTED: "asked to change plan",
  HEALTH_DEGRADED: "Platform health degraded",
  HEALTH_RECOVERED: "Platform health recovered",
};

function Activity() {
  const { api, can } = useSession();
  const feed = useQuery({
    queryKey: ["activity"],
    queryFn: () => ok(api.GET("/api/v1/admin/activity", { params: { query: { hours: 24 } } })),
    refetchInterval: 30_000,
    enabled: can("platform.metrics"),
  });
  const events = feed.data?.data ?? [];
  return (
    <Card>
      <CardHeader title="Activity" description="Last 24 hours across all hotels" />
      {feed.isLoading ? (
        <Skeleton className="m-5 h-10" />
      ) : events.length ? (
        <ul className="max-h-[340px] divide-y divide-line overflow-auto text-sm">
          {events.slice(0, 30).map((e) => (
            <li key={e.id} className="flex flex-wrap justify-between gap-2 px-5 py-2">
              {e.hotel_id ? (
                <span>
                  <Link className="font-medium text-blue hover:underline" href={`/hotels/${e.hotel_id}`}>
                    {e.hotel_name ?? "A hotel"}
                  </Link>{" "}
                  {EVENT_TEXT[e.type] ?? label(e.type.toLowerCase())}
                </span>
              ) : (
                <span className={e.type === "HEALTH_DEGRADED" ? "font-medium text-crit" : "font-medium text-good"}>
                  {EVENT_TEXT[e.type] ?? label(e.type.toLowerCase())}
                  {Array.isArray(e.payload.problems)
                    ? `: ${(e.payload.problems as { detail: string }[]).map((x) => x.detail).join("; ")}`
                    : ""}
                </span>
              )}
              <span className="text-muted">{new Date(e.created_at).toLocaleTimeString("en-ZA", { hour: "2-digit", minute: "2-digit" })}</span>
            </li>
          ))}
        </ul>
      ) : (
        <EmptyState title="Quiet day" body="No signups, approvals or plan requests in the last 24 hours." />
      )}
    </Card>
  );
}
