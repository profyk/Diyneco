"use client";

import { elapsed, formatMoney, ok } from "@diyneco/api-client";
import {
  BarList,
  Card,
  CardHeader,
  cn,
  ColumnChart,
  EmptyState,
  Icon,
  type IconName,
  LineChart,
  PageHeader,
  Skeleton,
  StackedColumns,
  StatTile,
  Table,
  Td,
  Th,
} from "@diyneco/shared-ui";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";

import { isoDay, OrderStatus } from "../common";
import { useMe, useSession } from "../session";

// The day at a glance: what needs someone now, how the house is doing, and how the last days
// went. Every part appears only for people who may read it, so a waiter and an owner see
// different pages; the API refuses the rest anyway.

const ACTIVE = ["NEW", "ACCEPTED", "PREPARING", "READY", "ASSIGNED", "PICKED_UP", "DELIVERED"];
const PERIODS = [7, 14, 30] as const;

const shortDay = (day: string) => new Date(`${day}T12:00:00Z`).toLocaleDateString("en-ZA", { day: "numeric", month: "short" });
const longDay = (day: string) => new Date(`${day}T12:00:00Z`).toLocaleDateString("en-ZA", { weekday: "short", day: "numeric", month: "short" });

export function Dashboard() {
  const { can } = useSession();
  const { me } = useMe();
  const hour = new Date().getHours();
  return (
    <>
      <PageHeader
        title={`Good ${hour < 12 ? "morning" : hour < 18 ? "afternoon" : "evening"}, ${me.user?.name.split(" ")[0] ?? ""}`}
        description={new Date().toLocaleDateString("en-ZA", { weekday: "long", day: "numeric", month: "long" })}
        actions={<QuickActions />}
      />
      <div className="flex flex-col gap-6">
        <Today />
        {can("hotel.update") ? <Setup /> : null}
        {can("reports.read") || can("reports.finance") ? <Trends /> : null}
        {can("orders.read") ? <LiveOrders /> : null}
      </div>
    </>
  );
}

function QuickActions() {
  const { can } = useSession();
  const actions: { href: string; label: string; icon: IconName; perm: string }[] = [
    { href: "/stays", label: "Check in", icon: "door", perm: "stays.read" },
    { href: "/bookings", label: "Bookings", icon: "book", perm: "stays.read" },
    { href: "/service", label: "Open a bill", icon: "receipt", perm: "service.use" },
    { href: "/menu", label: "Menu", icon: "utensils", perm: "menu.read" },
  ];
  return (
    <>
      {actions
        .filter((a) => can(a.perm))
        .slice(0, 3)
        .map((a, i) => (
          <Link
            key={a.label}
            href={a.href}
            className={cn(
              "inline-flex h-10 items-center gap-2 rounded-[10px] border px-4 text-sm font-medium transition",
              i === 0 ? "border-transparent bg-brand text-on-brand hover:opacity-90" : "border-line bg-surface text-ink hover:bg-surface-2",
            )}
          >
            <Icon name={a.icon} className="size-4" />
            {a.label}
          </Link>
        ))}
    </>
  );
}

const SETUP_LINKS: Record<string, { href: string; perm: string }> = {
  hotel_profile: { href: "/settings", perm: "hotel.read" },
  settings: { href: "/settings", perm: "hotel.read" },
  room_types: { href: "/rooms", perm: "rooms.read" },
  rooms: { href: "/rooms", perm: "rooms.read" },
  menu: { href: "/menu", perm: "menu.read" },
  kitchen_stations: { href: "/menu", perm: "menu.read" },
  devices: { href: "/devices", perm: "devices.read" },
  staff_invites: { href: "/staff", perm: "staff.read" },
  tablet_pairing: { href: "/devices", perm: "devices.read" },
  room_charging: { href: "/settings", perm: "hotel.read" },
};

/** What is left before the hotel can take orders; gone once everything is done. */
function Setup() {
  const { api, can } = useSession();
  const { data } = useQuery({ queryKey: ["onboarding"], queryFn: () => ok(api.GET("/api/v1/hotel/onboarding")) });
  if (!data || data.completed >= data.total) return null;
  return (
    <Card>
      <CardHeader title="Get your hotel ready" description={`${data.completed} of ${data.total} steps done`} />
      <div className="px-5 pt-4">
        <div className="h-1.5 overflow-hidden rounded-full bg-surface-2" role="progressbar" aria-label="Setup" aria-valuenow={data.completed} aria-valuemin={0} aria-valuemax={data.total}>
          <div className="h-full rounded-full bg-good" style={{ width: `${(data.completed / data.total) * 100}%` }} />
        </div>
      </div>
      <ul className="grid gap-x-8 px-5 py-3 text-sm sm:grid-cols-2">
        {data.steps.map((s) => (
          <li key={s.key} className="flex items-center gap-3 py-2">
            {s.done ? <Icon name="check" className="size-5 shrink-0 text-good" /> : <span className="size-[18px] shrink-0 rounded-full border-2 border-line" aria-hidden />}
            <StepTitle step={s} link={SETUP_LINKS[s.key]} can={can} />
            <span className="sr-only">{s.done ? "Done" : "To do"}</span>
          </li>
        ))}
      </ul>
    </Card>
  );
}

function StepTitle({ step, link, can }: { step: { title: string; done: boolean }; link?: { href: string; perm: string }; can: (p: string) => boolean }) {
  if (step.done) return <span className="text-muted">{step.title}</span>;
  if (!link || !can(link.perm)) return <span className="font-medium text-ink">{step.title}</span>;
  return (
    <Link href={link.href} className="font-medium text-blue hover:underline">
      {step.title}
    </Link>
  );
}

function Today() {
  const { api, can } = useSession();
  const today = isoDay();
  const rooms = useQuery({
    queryKey: ["rooms", "all"],
    queryFn: () => ok(api.GET("/api/v1/rooms", { params: { query: { limit: 200 } } })),
    enabled: can("rooms.read"),
  });
  const orders = useOrders();
  const revenue = useQuery({
    queryKey: ["reports", "revenue", today],
    queryFn: () => ok(api.GET("/api/v1/reports/revenue", { params: { query: { from: today, to: today } } })),
    enabled: can("reports.finance"),
  });
  const arrivals = useQuery({
    queryKey: ["stays", "arriving", today],
    queryFn: () => ok(api.GET("/api/v1/stays", { params: { query: { status: "reserved", from: today, to: today, limit: 200 } } })),
    enabled: can("stays.read"),
  });
  const inHouse = useQuery({
    queryKey: ["stays", "inhouse"],
    queryFn: () => ok(api.GET("/api/v1/stays", { params: { query: { status: "active", limit: 200 } } })),
    enabled: can("stays.read"),
  });
  const requests = useQuery({
    queryKey: ["requests", "open", "count"],
    queryFn: () => ok(api.GET("/api/v1/requests", { params: { query: { scope: "open", limit: 1 } } })),
    enabled: can("requests.view"),
  });

  const roomList = rooms.data?.data ?? [];
  const occupied = roomList.filter((r) => r.status === "occupied").length;
  const sellable = roomList.filter((r) => r.status !== "out_of_service").length;
  const cleaning = roomList.filter((r) => r.status === "cleaning").length;
  const orderList = orders.data?.data ?? [];
  const pending = orderList.filter((o) => o.status === "PENDING_APPROVAL").length;
  const active = orderList.filter((o) => ACTIVE.includes(o.status)).length;
  const arriving = (arrivals.data?.data ?? []).filter((s) => s.arrival_date === today).length;
  const leaving = (inHouse.data?.data ?? []).filter((s) => s.departure_date === today).length;
  const overdue = (inHouse.data?.data ?? []).filter((s) => s.departure_date < today).length;
  const waiting = requests.data?.summary.open ?? 0;

  const say = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;
  const attention: { key: string; icon: IconName; text: string; href: string }[] = [];
  if (pending) attention.push({ key: "a", icon: "clipboard", text: say(pending, "order is waiting for approval", "orders are waiting for approval"), href: "/approvals" });
  if (waiting) attention.push({ key: "r", icon: "bell", text: say(waiting, "guest request is open", "guest requests are open"), href: "/requests" });
  if (overdue) attention.push({ key: "o", icon: "calendar", text: say(overdue, "guest is past their departure date", "guests are past their departure date"), href: "/stays" });
  if (cleaning) attention.push({ key: "c", icon: "sparkle", text: say(cleaning, "room is waiting to be cleaned", "rooms are waiting to be cleaned"), href: "/housekeeping" });

  return (
    <>
      <div className="grid grid-cols-2 gap-4 xl:grid-cols-4">
        {can("rooms.read") ? (
          <StatTile
            icon="bed"
            label="Occupancy"
            value={rooms.isLoading ? "…" : `${sellable ? Math.round((occupied / sellable) * 100) : 0}%`}
            hint={`${occupied} of ${sellable} rooms occupied`}
          />
        ) : null}
        {can("stays.read") ? (
          <StatTile
            icon="door"
            label="Arriving today"
            value={arrivals.isLoading ? "…" : arriving}
            hint={inHouse.isLoading ? undefined : `${leaving} leaving today`}
          />
        ) : null}
        {can("orders.read") ? (
          <StatTile icon="utensils" label="Orders in progress" value={orders.isLoading ? "…" : active} hint={pending ? `${pending} waiting for approval` : "None waiting for approval"} />
        ) : null}
        {can("reports.finance") ? (
          <StatTile
            icon="card"
            label="Revenue today"
            value={revenue.data ? formatMoney(revenue.data.total.revenue) : "…"}
            hint={revenue.data ? `Tips ${formatMoney(revenue.data.total.tips)} (not revenue)` : undefined}
          />
        ) : null}
      </div>
      {attention.length ? (
        <Card>
          <CardHeader title="Needs attention" />
          <ul className="divide-y divide-line">
            {attention.map((a) => (
              <li key={a.key}>
                <Link href={a.href} className="flex min-h-14 items-center gap-3 px-5 py-3 text-sm font-medium text-ink last:rounded-b-[var(--radius-card)] hover:bg-surface-2">
                  <span className="flex size-9 shrink-0 items-center justify-center rounded-xl bg-warn-bg text-warn">
                    <Icon name={a.icon} className="size-[18px]" />
                  </span>
                  {a.text}
                  <Icon name="chevronRight" className="ml-auto size-4 shrink-0 text-muted" />
                </Link>
              </li>
            ))}
          </ul>
        </Card>
      ) : null}
    </>
  );
}

function Trends() {
  const { api, can } = useSession();
  const [days, setDays] = useState<(typeof PERIODS)[number]>(14);
  const range = { from: isoDay(1 - days), to: isoDay() };
  const query = { params: { query: range } };
  const finance = can("reports.finance");
  const reads = can("reports.read");
  const revenue = useQuery({ queryKey: ["reports", "revenue", range], queryFn: () => ok(api.GET("/api/v1/reports/revenue", query)), enabled: finance });
  const occupancy = useQuery({ queryKey: ["reports", "occupancy", range], queryFn: () => ok(api.GET("/api/v1/reports/occupancy", query)), enabled: reads });
  const orders = useQuery({ queryKey: ["reports", "orders", range], queryFn: () => ok(api.GET("/api/v1/reports/orders", query)), enabled: reads });
  const items = useQuery({ queryKey: ["reports", "items", range], queryFn: () => ok(api.GET("/api/v1/reports/items", query)), enabled: reads });

  const total = revenue.data?.total;
  const currency = total?.revenue.currency ?? "ZAR";
  const money = (minor: number) => formatMoney({ amount_minor: minor, currency });
  // Axis labels leave the cents out; the tooltip and the table have the exact amount.
  const exponent = new Intl.NumberFormat("en", { style: "currency", currency }).resolvedOptions().maximumFractionDigits ?? 2;
  const short = (minor: number) => new Intl.NumberFormat("en", { notation: "compact", maximumFractionDigits: 1 }).format(minor / 10 ** exponent);
  const hours = Array.from({ length: 24 }, (_, h) => ({ hour: h, orders: orders.data?.by_hour.find((x) => x.hour === h)?.orders ?? 0 }));
  const top = [...(items.data?.items ?? [])].sort((a, b) => b.quantity - a.quantity).slice(0, 6);

  return (
    <section aria-labelledby="trends" className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 id="trends" className="font-display text-lg font-semibold text-ink">
          How it is going
        </h2>
        <div role="radiogroup" aria-label="Period" className="flex rounded-[10px] border border-line bg-surface p-0.5">
          {PERIODS.map((p) => (
            <button
              key={p}
              type="button"
              role="radio"
              aria-checked={days === p}
              onClick={() => setDays(p)}
              className={cn("rounded-lg px-3 py-1.5 text-sm", days === p ? "bg-tint font-medium text-blue" : "text-muted hover:text-ink")}
            >
              {p} days
            </button>
          ))}
        </div>
      </div>
      <div className="grid gap-6 lg:grid-cols-3">
        {finance ? (
          <Card className="lg:col-span-2">
            <CardHeader
              title="Revenue"
              description={total ? `${money(total.revenue.amount_minor)} in ${days} days, tips not included` : "By day"}
              actions={
                <Link href="/reports" className="text-sm font-medium text-blue hover:underline">
                  Reports
                </Link>
              }
            />
            <div className="p-5">
              {revenue.data ? (
                <StackedColumns
                  title={`Revenue per day for the last ${days} days (${currency})`}
                  series={[
                    { key: "rooms", label: "Rooms" },
                    { key: "fnb", label: "Food and drink" },
                    { key: "other", label: "Other" },
                  ]}
                  points={revenue.data.days
                    .filter((d) => d.date)
                    .map((d) => ({
                      label: shortDay(d.date ?? ""),
                      title: longDay(d.date ?? ""),
                      values: { rooms: d.accommodation.amount_minor, fnb: d.fnb.amount_minor, other: d.other.amount_minor },
                    }))}
                  format={short}
                  formatFull={money}
                />
              ) : (
                <Skeleton className="h-60" />
              )}
            </div>
          </Card>
        ) : null}
        {reads ? (
          <>
            <Card className={finance ? undefined : "lg:col-span-2"}>
              <CardHeader title="Occupancy" description={occupancy.data ? `${Math.round(occupancy.data.total.occupancy_bp / 100)}% on average` : "By night"} />
              <div className="p-5">
                {occupancy.data ? (
                  <LineChart
                    title={`Occupancy per night for the last ${days} days`}
                    max={100}
                    height={240}
                    format={(n) => `${n}%`}
                    points={occupancy.data.nights.map((n) => ({
                      label: shortDay(n.date),
                      value: n.occupancy_bp / 100,
                      tooltip: `${longDay(n.date)}: ${Math.round(n.occupancy_bp / 100)}%, ${n.occupied} of ${n.rooms} rooms`,
                    }))}
                  />
                ) : (
                  <Skeleton className="h-60" />
                )}
              </div>
            </Card>
            <Card className="lg:col-span-2">
              <CardHeader
                title="Busiest hours"
                description={orders.data ? `${orders.data.orders} orders in ${days} days${orders.data.orders ? `, ${formatMoney(orders.data.average_order_value)} on average` : ""}` : "Orders by hour"}
              />
              <div className="p-5">
                {orders.data ? (
                  <ColumnChart
                    title={`Orders by hour of the day, last ${days} days`}
                    points={hours.map((h) => {
                      const at = `${String(h.hour).padStart(2, "0")}:00`;
                      return { label: at, value: h.orders, tooltip: `${at}: ${h.orders} ${h.orders === 1 ? "order" : "orders"}` };
                    })}
                  />
                ) : (
                  <Skeleton className="h-52" />
                )}
              </div>
            </Card>
            <Card>
              <CardHeader title="Most ordered" description={`Last ${days} days`} />
              <div className="p-5">
                {items.data ? (
                  <BarList
                    empty="No orders in this period."
                    rows={top.map((i) => ({ key: i.menu_item_id ?? i.name, label: i.name, value: i.quantity, display: i.quantity, detail: finance ? formatMoney(i.revenue) : undefined }))}
                  />
                ) : (
                  <Skeleton className="h-52" />
                )}
              </div>
            </Card>
          </>
        ) : null}
      </div>
    </section>
  );
}

function useOrders() {
  const { api, can } = useSession();
  return useQuery({
    queryKey: ["orders", "recent"],
    queryFn: () => ok(api.GET("/api/v1/orders", { params: { query: { limit: 50 } } })),
    enabled: can("orders.read"),
  });
}

function LiveOrders() {
  const orders = useOrders();
  const list = orders.data?.data ?? [];
  const open = [...list.filter((o) => o.status === "PENDING_APPROVAL"), ...list.filter((o) => ACTIVE.includes(o.status))];
  return (
    <Card>
      <CardHeader
        title="Live orders"
        description="Updates as the kitchen and room service work"
        actions={
          <Link href="/orders" className="text-sm font-medium text-blue hover:underline">
            All orders
          </Link>
        }
      />
      {orders.isLoading ? (
        <div className="space-y-2 p-5">
          <Skeleton />
          <Skeleton />
          <Skeleton />
        </div>
      ) : !open.length ? (
        <EmptyState title="No open orders" body="New orders from room tablets appear here instantly." />
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>Order</Th>
              <Th>Room</Th>
              <Th>Status</Th>
              <Th>Waiting</Th>
              <Th className="text-right">Total</Th>
            </tr>
          </thead>
          <tbody>
            {open.map((o) => (
              <tr key={o.id} className="hover:bg-surface-2">
                <Td>
                  <Link className="font-mono text-blue hover:underline" href={`/orders?open=${o.id}`}>
                    #{o.number}
                  </Link>
                </Td>
                <Td>{o.room}</Td>
                <Td>
                  <OrderStatus status={o.status} />
                </Td>
                <Td className="tabular-nums text-muted">{elapsed(o.created_at)}</Td>
                <Td className="text-right tabular-nums">{formatMoney(o.total)}</Td>
              </tr>
            ))}
          </tbody>
        </Table>
      )}
    </Card>
  );
}
