"use client";

import {
  ApiError,
  type components,
  connectRealtime,
  createApi,
  formatMoney,
  formatTime,
  newIdempotencyKey,
  ok,
  setDisplayLocale,
} from "@diyneco/api-client";
import {
  ApiGate,
  Badge,
  Button,
  cn,
  type DeviceSetup,
  DeviceSetupForm,
  Dialog,
  ErrorNotice,
  Field,
  Icon,
  type IconName,
  Input,
  Spinner,
  Textarea,
  ThemeSwitch,
} from "@diyneco/shared-ui";
import { QueryClient, QueryClientProvider, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { API_CHOICE_NEEDED, API_URL, APP_VERSION, apiReady, apiUrl } from "./config";
import { PhoneButton } from "./Phones";
import { ServiceNote } from "./Service";
import { credential, currentDeviceToken, DeviceRevoked, getDeviceToken } from "./device";

type MenuItem = components["schemas"]["GuestMenuItem"];
type ModifierGroup = components["schemas"]["ModifierGroupOut"];
type Quote = components["schemas"]["Quote"];
type CartLine = { key: string; item: MenuItem; quantity: number; options: string[]; note: string };
type Tab = "home" | "menu" | "orders" | "requests" | "bill" | "info";
type RequestKind = components["schemas"]["GuestRequestCreate"]["kind"];

const IDLE_MS = 3 * 60_000;

const api = createApi({ baseUrl: apiUrl, getToken: currentDeviceToken, refresh: () => getDeviceToken(true) });

export function GuestApp() {
  return (
    <ApiGate ready={apiReady} needed={API_CHOICE_NEEDED}>
      <GuestAppMain />
    </ApiGate>
  );
}

function GuestAppMain() {
  const [client] = useState(
    () => new QueryClient({ defaultOptions: { queries: { retry: 1, staleTime: 10_000, refetchOnWindowFocus: false } } }),
  );
  const [paired, setPaired] = useState<boolean | null>(null);
  useEffect(() => setPaired(Boolean(credential.get())), []);
  return (
    <QueryClientProvider client={client}>
      <div className="kiosk min-h-dvh bg-bg">
        {paired === null ? null : paired ? (
          <Room onUnpaired={() => setPaired(false)} />
        ) : (
          <PairScreen onDone={() => setPaired(true)} />
        )}
      </div>
    </QueryClientProvider>
  );
}

/** Set-up (D82): Hotel ID, the room's 8-digit setup code and the issuing manager's PIN. */
function PairScreen({ onDone }: { onDone: () => void }) {
  const pair = async ({ hotelCode, code, pin }: DeviceSetup) => {
    const res = await fetch(`${API_URL}/api/v1/devices/pair`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "Idempotency-Key": newIdempotencyKey() },
      body: JSON.stringify({
        hotel_code: hotelCode,
        code,
        pin,
        device_info: { os: navigator.platform || "browser", app_version: APP_VERSION },
      }),
    });
    const body = await res.json();
    if (!res.ok) throw new ApiError(res.status, body.error);
    if (body.kind !== "guest") {
      throw new ApiError(422, { code: "PAIRING_INVALID", message: "That code is for a kitchen display. Create a room tablet code.", request_id: null, details: {} });
    }
    credential.set(body.device_credential);
    onDone();
  };
  return (
    <DeviceSetupForm
      title="Set up this tablet"
      intro="A manager creates a setup code for this room in the Merchant app, under Devices."
      submitLabel="Set up tablet"
      onSubmit={pair}
    />
  );
}

function Room({ onUnpaired }: { onUnpaired: () => void }) {
  const qc = useQueryClient();
  const [tab, setTab] = useState<Tab>("home");
  const [cart, setCart] = useState<CartLine[]>([]);
  const lastTouch = useRef(Date.now());

  /** Drops everything about the current guest (checkout, room move, manager reset). */
  const resetGuest = useCallback(() => {
    setCart([]);
    setTab("home");
    qc.removeQueries({ predicate: (q) => q.queryKey[0] !== "session" });
    void qc.invalidateQueries({ queryKey: ["session"] });
  }, [qc]);

  const session = useQuery({
    queryKey: ["session"],
    queryFn: async () => {
      await getDeviceToken();
      const out = await ok(api.GET("/api/v1/guest/session"));
      setDisplayLocale(out.hotel.locale as string | undefined, out.hotel.timezone as string | undefined);
      return out;
    },
    refetchInterval: 60_000,
    retry: (n, err) => !(err instanceof DeviceRevoked) && n < 2,
  });
  useEffect(() => {
    if (session.error instanceof DeviceRevoked) onUnpaired();
  }, [session.error, onUnpaired]);

  useEffect(() => {
    const rt = connectRealtime({
      baseUrl: API_URL,
      getToken: () => getDeviceToken(),
      onEvent: (e) => {
        if (e.type === "RESET_ROOM_SESSION" || e.type === "STAY_CHECKED_IN") resetGuest();
        else void qc.invalidateQueries();
      },
      onFatal: (code) => (code === 4409 ? onUnpaired() : void qc.invalidateQueries({ queryKey: ["session"] })),
    });
    return () => rt.close();
  }, [qc, resetGuest, onUnpaired]);

  useEffect(() => {
    let done: string[] = [];
    const beat = async () => {
      try {
        await getDeviceToken();
        const r = await ok(api.POST("/api/v1/devices/heartbeat", { body: { app_version: APP_VERSION, completed_commands: done as never } }));
        done = [];
        if (r.commands.includes("RESET")) {
          resetGuest();
          done.push("RESET");
        }
      } catch (e) {
        if (e instanceof DeviceRevoked) onUnpaired();
      }
    };
    void beat();
    const t = setInterval(beat, 60_000);
    return () => clearInterval(t);
  }, [resetGuest, onUnpaired]);

  // A guest who walks away leaves no half-finished cart for the next person.
  useEffect(() => {
    const t = setInterval(() => {
      if (Date.now() - lastTouch.current > IDLE_MS) {
        setCart([]);
        setTab("home");
      }
    }, 15_000);
    return () => clearInterval(t);
  }, []);

  const s = session.data;
  if (!s) {
    return (
      <main className="flex min-h-dvh items-center justify-center">
        <Spinner className="size-8 text-muted" />
      </main>
    );
  }
  const hotel = s.hotel as { name?: string; logo_url?: string | null };
  const room = s.room as { number?: string };

  if (s.state !== "active") {
    const text =
      s.state === "idle"
        ? `Room ${room.number}. Ordering opens once you are checked in.`
        : s.state === "locked"
          ? "This tablet is paused. Please contact reception."
          : "Service is unavailable right now. Please contact reception.";
    return (
      <main className="flex min-h-dvh flex-col items-center justify-center gap-5 p-8 text-center">
        {hotel.logo_url ? <img src={hotel.logo_url} alt="" className="max-h-40 max-w-60 object-contain" /> : null}
        <h1 className="font-display text-4xl font-semibold text-ink">{s.state === "idle" ? `Welcome to ${hotel.name}` : hotel.name}</h1>
        <p className="max-w-lg text-lg text-muted">{text}</p>
      </main>
    );
  }

  const tabs: { key: Tab; label: string; icon: IconName }[] = [
    { key: "home", label: "Home", icon: "home" },
    { key: "menu", label: "Menu", icon: "utensils" },
    { key: "orders", label: "My orders", icon: "receipt" },
    { key: "requests", label: "Requests", icon: "bell" },
    { key: "bill", label: "My bill", icon: "card" },
    { key: "info", label: "Hotel info", icon: "book" },
  ];
  // A rail of large targets beside the page; on a small tablet, a bar along the bottom.
  return (
    <div className="flex min-h-dvh flex-col-reverse lg:flex-row" onPointerDown={() => (lastTouch.current = Date.now())}>
      <nav
        aria-label="Sections"
        className="sticky bottom-0 z-20 flex shrink-0 justify-around gap-1 border-t border-line bg-surface p-2 lg:top-0 lg:h-dvh lg:w-32 lg:flex-col lg:justify-start lg:gap-2 lg:border-r lg:border-t-0 lg:p-3"
      >
        {hotel.logo_url ? (
          <img src={hotel.logo_url} alt="" className="mx-auto mb-3 hidden max-h-16 w-20 object-contain lg:block" />
        ) : (
          <span className="mx-auto mb-3 hidden size-14 items-center justify-center rounded-2xl bg-brand font-display text-2xl font-semibold text-on-brand lg:flex" aria-hidden>
            {(hotel.name ?? "D").charAt(0)}
          </span>
        )}
        {tabs.map((t) => (
          <button
            key={t.key}
            type="button"
            aria-current={tab === t.key ? "page" : undefined}
            onClick={() => {
              setTab(t.key);
              window.scrollTo({ top: 0 });
            }}
            className={cn(
              "flex min-h-16 min-w-0 flex-1 flex-col items-center justify-center gap-1.5 rounded-2xl text-[11px] font-medium sm:px-1 sm:text-sm transition active:scale-[0.97] lg:min-h-20 lg:flex-none",
              tab === t.key ? "bg-tint font-semibold text-blue" : "text-muted",
            )}
          >
            <Icon name={t.icon} className="size-6" />
            <span className="max-w-full truncate">{t.label}</span>
          </button>
        ))}
      </nav>
      <div className="mx-auto flex w-full min-w-0 max-w-7xl flex-1 flex-col">
        <header className="flex flex-wrap items-center justify-between gap-3 px-5 pt-5 lg:px-10 lg:pt-7">
          <div>
            <p className="font-display text-xl font-semibold text-ink">{hotel.name}</p>
            <p className="text-muted">Room {room.number}</p>
          </div>
          <div className="flex items-center gap-2">
            <PhoneButton api={api} />
            <ThemeSwitch />
          </div>
        </header>
        {!s.ordering_enabled && (tab === "menu" || tab === "home") ? (
          <p className="mx-5 mt-4 rounded-xl bg-warn-bg px-5 py-3 text-warn lg:mx-10">Room charges are paused for this room. Please contact reception.</p>
        ) : null}
        <main className="flex-1 px-5 pb-8 pt-6 lg:px-10">
          {tab === "home" ? <HomeTab go={setTab} /> : null}
          {tab === "menu" ? (
            <MenuTab cart={cart} setCart={setCart} enabled={s.ordering_enabled} onOrdered={() => { setCart([]); setTab("orders"); }} />
          ) : null}
          {tab === "orders" ? <OrdersTab /> : null}
          {tab === "requests" ? <RequestsTab /> : null}
          {tab === "bill" ? <BillTab /> : null}
          {tab === "info" ? <InfoTab /> : null}
        </main>
      </div>
    </div>
  );
}

/** The welcome: what is on its way, then the four things guests come to the tablet for. */
function HomeTab({ go }: { go: (t: Tab) => void }) {
  const orders = useQuery({ queryKey: ["orders"], queryFn: () => ok(api.GET("/api/v1/guest/orders")), refetchInterval: 30_000 });
  const info = useQuery({ queryKey: ["info"], queryFn: () => ok(api.GET("/api/v1/guest/info")) });
  const onTheWay = (orders.data?.data ?? []).filter((o) => !["DELIVERED", "CLOSED", "DECLINED", "CANCELLED"].includes(o.status));
  const hour = new Date().getHours();
  const doors: { tab: Tab; title: string; text: string; icon: IconName }[] = [
    { tab: "menu", title: "Order food and drinks", text: "Brought to your room and added to your bill", icon: "utensils" },
    { tab: "requests", title: "Ask for something", text: "Towels, cleaning, a wake-up call or a repair", icon: "bell" },
    { tab: "bill", title: "See your bill", text: "What you have spent so far", icon: "card" },
    { tab: "info", title: "About the hotel", text: "Wi-Fi, checkout, facilities and contacts", icon: "book" },
  ];
  return (
    <section className="flex flex-col gap-6">
      <div>
        <h1 className="font-display text-4xl font-semibold tracking-tight text-ink lg:text-5xl">Good {hour < 12 ? "morning" : hour < 18 ? "afternoon" : "evening"}</h1>
        <p className="mt-2 text-xl text-muted">What can we do for you?</p>
      </div>
      {onTheWay.map((o) => (
        <button key={o.id} type="button" onClick={() => go("orders")} className="flex min-h-20 w-full items-center gap-4 rounded-[var(--radius-card)] bg-tint px-6 py-4 text-left">
          <Icon name="truck" className="size-7 shrink-0 text-blue" />
          <span className="min-w-0 flex-1">
            <span className="block text-lg font-semibold text-ink">{STEP_LABEL[o.status] ?? o.status}</span>
            <span className="block truncate text-muted">{o.items.map((i) => `${i.quantity}× ${i.name}`).join(", ")}</span>
          </span>
          <Icon name="chevronRight" className="size-6 shrink-0 text-muted" />
        </button>
      ))}
      <div className="grid gap-4 sm:grid-cols-2">
        {doors.map((d, i) => (
          <button
            key={d.tab}
            type="button"
            onClick={() => go(d.tab)}
            className={cn(
              "flex min-h-24 items-center gap-4 rounded-3xl p-5 text-left transition active:scale-[0.99] sm:min-h-44 sm:flex-col sm:items-start sm:justify-between sm:p-6",
              i === 0 ? "bg-brand text-on-brand" : "border border-line bg-surface text-ink shadow-card",
            )}
          >
            <span className={cn("flex size-14 shrink-0 items-center justify-center rounded-2xl", i === 0 ? "bg-white/15" : "bg-tint text-blue")}>
              <Icon name={d.icon} className="size-7" />
            </span>
            <span>
              <span className="block font-display text-xl font-semibold sm:text-2xl">{d.title}</span>
              <span className={cn("mt-1 block text-base", i === 0 ? "text-on-brand/80" : "text-muted")}>{d.text}</span>
            </span>
          </button>
        ))}
      </div>
      {info.data ? (
        <dl className="flex flex-wrap gap-x-10 gap-y-4 rounded-[var(--radius-card)] border border-line bg-surface px-6 py-5">
          {[
            ["Checkout by", info.data.checkout_time.slice(0, 5)],
            ["Wi-Fi", info.data.wifi_name],
            ["Reception", info.data.phone],
          ].map(([k, v]) =>
            v ? (
              <div key={k}>
                <dt className="text-sm text-muted">{k}</dt>
                <dd className="text-lg font-semibold text-ink">{v}</dd>
              </div>
            ) : null,
          )}
        </dl>
      ) : null}
    </section>
  );
}

function MenuTab({ cart, setCart, enabled, onOrdered }: { cart: CartLine[]; setCart: (c: CartLine[]) => void; enabled: boolean; onOrdered: () => void }) {
  const menu = useQuery({ queryKey: ["menu"], queryFn: () => ok(api.GET("/api/v1/guest/menu")) });
  const [category, setCategory] = useState<string | null>(null);
  const [section, setSection] = useState<string | null>(null);
  const [picking, setPicking] = useState<MenuItem | null>(null);
  const [review, setReview] = useState(false);
  const all = menu.data?.categories ?? [];
  // Two levels: Food / Drinks, then that section's categories (Starters, Mains... Coffees, Wines...).
  const sections = (["food", "drinks"] as const).filter((x) => all.some((c) => c.section === x));
  const activeSection = section ?? sections[0] ?? "food";
  const cats = sections.length > 1 ? all.filter((c) => c.section === activeSection) : all;
  const current = cats.find((c) => c.id === category) ?? cats[0];
  const count = cart.reduce((n, l) => n + l.quantity, 0);
  return (
    <div>
      <div className="sticky top-0 z-10 -mx-5 mb-5 flex flex-col gap-3 bg-bg px-5 py-3 lg:-mx-10 lg:px-10">
        {sections.length > 1 ? (
          <div className="flex w-full max-w-sm gap-1 rounded-full border border-line bg-surface p-1" role="tablist" aria-label="Food or drinks">
            {sections.map((x) => (
              <button
                key={x}
                role="tab"
                aria-selected={activeSection === x}
                onClick={() => {
                  setSection(x);
                  setCategory(null);
                }}
                className={cn("min-h-12 flex-1 rounded-full px-5 text-lg font-semibold", activeSection === x ? "bg-brand text-on-brand" : "text-ink")}
              >
                {x === "food" ? "Food" : "Drinks"}
              </button>
            ))}
          </div>
        ) : null}
        <nav className="flex gap-2 overflow-x-auto pb-1" aria-label="Categories">
          {cats.map((c) => (
            <button
              key={c.id}
              type="button"
              aria-current={current?.id === c.id ? "true" : undefined}
              onClick={() => setCategory(c.id)}
              className={cn(
                "min-h-12 shrink-0 rounded-full border px-5 text-base font-medium transition",
                current?.id === c.id ? "border-blue bg-tint font-semibold text-blue" : "border-line bg-surface text-ink",
              )}
            >
              {c.name}
            </button>
          ))}
        </nav>
      </div>
      {menu.data?.service ? <ServiceNote rule={menu.data.service} className="mb-4" /> : null}
      {menu.isLoading ? <Spinner className="m-10 size-8 text-muted" /> : null}
      <section className={cn("grid grid-cols-1 gap-5 sm:grid-cols-2 xl:grid-cols-3", count > 0 && "pb-24")}>
        {current?.items.map((item) => (
          <button
            key={item.id}
            type="button"
            disabled={!item.available_now || !enabled}
            onClick={() => setPicking(item)}
            className="flex flex-col overflow-hidden rounded-3xl border border-line bg-surface text-left shadow-card transition active:scale-[0.99] disabled:opacity-50"
          >
            {item.image_url ? <img src={item.image_url} alt="" loading="lazy" className="aspect-[16/10] w-full object-cover" /> : null}
            <div className="flex w-full flex-1 flex-col gap-1.5 p-5">
              <p className="font-display text-xl font-semibold text-ink">{item.name}</p>
              {item.description ? <p className="line-clamp-2 text-muted">{item.description}</p> : null}
              {item.dietary_tags.length ? <p className="text-sm font-medium text-teal">{item.dietary_tags.join(" · ").replace(/_/g, " ")}</p> : null}
              {(item.modifier_groups as ModifierGroup[]).some((g) => g.min_select > 0) ? <p className="text-sm text-muted">Choose your options</p> : null}
              <div className="mt-auto flex items-center justify-between gap-3 pt-3">
                <span className="text-xl font-semibold tabular-nums text-ink">{formatMoney(item.price)}</span>
                {item.available_now ? (
                  <span className="flex size-11 items-center justify-center rounded-full bg-tint text-blue" aria-hidden>
                    <Icon name="plus" className="size-6" />
                  </span>
                ) : (
                  <Badge>{item.next_available_at ? `From ${formatTime(item.next_available_at)}` : "Not available"}</Badge>
                )}
              </div>
            </div>
          </button>
        ))}
      </section>
      {count ? (
        <div className="fixed inset-x-5 bottom-24 z-20 mx-auto max-w-2xl lg:bottom-6 lg:left-40">
          <Button size="xl" className="w-full rounded-2xl shadow-float" onClick={() => setReview(true)}>
            Review order · {count} item{count === 1 ? "" : "s"}
          </Button>
        </div>
      ) : null}
      {picking ? (
        <ItemDialog item={picking} onClose={() => setPicking(null)} onAdd={(l) => { setCart([...cart, l]); setPicking(null); }} />
      ) : null}
      {review ? <ReviewDialog cart={cart} setCart={setCart} onClose={() => setReview(false)} onOrdered={() => { setReview(false); onOrdered(); }} /> : null}
    </div>
  );
}

const QUICK_NOTES = ["No onion", "No salt", "Extra spicy", "Not spicy", "Sauce on the side", "No ice", "Cut in half"];

function ItemDialog({ item, onClose, onAdd }: { item: MenuItem; onClose: () => void; onAdd: (l: CartLine) => void }) {
  const groups = item.modifier_groups as ModifierGroup[];
  const [quantity, setQuantity] = useState(1);
  const [picked, setPicked] = useState<string[]>([]);
  const [note, setNote] = useState("");
  const [tried, setTried] = useState(false);
  const count = (g: ModifierGroup) => g.options.filter((o) => picked.includes(o.id)).length;
  const missing = groups.filter((g) => count(g) < g.min_select);
  const valid = missing.length === 0 && groups.every((g) => count(g) <= g.max_select);
  const toggle = (g: ModifierGroup, id: string) => {
    const inGroup = picked.filter((p) => g.options.some((o) => o.id === p));
    if (picked.includes(id)) return setPicked(picked.filter((p) => p !== id));
    if (g.max_select === 1) return setPicked([...picked.filter((p) => !inGroup.includes(p)), id]);
    if (inGroup.length < g.max_select) setPicked([...picked, id]);
  };
  // Shown for guidance only; the server prices the order and the guest confirms its total.
  const extras = groups.flatMap((g) => g.options).filter((o) => picked.includes(o.id)).reduce((sum, o) => sum + o.price_delta.amount_minor, 0);
  const lineTotal = { amount_minor: (item.price.amount_minor + extras) * quantity, currency: item.price.currency };
  const addQuick = (q: string) => setNote((n) => (n.toLowerCase().includes(q.toLowerCase()) ? n : (n ? `${n}, ${q}` : q).slice(0, 200)));
  return (
    <Dialog
      open
      onClose={onClose}
      size="lg"
      title={item.name}
      footer={
        <div className="flex w-full flex-wrap items-center gap-3">
          <Button size="lg" variant="secondary" aria-label="One fewer" onClick={() => setQuantity(Math.max(1, quantity - 1))}>
            −
          </Button>
          <span className="w-8 text-center text-xl font-semibold tabular-nums">{quantity}</span>
          <Button size="lg" variant="secondary" aria-label="One more" onClick={() => setQuantity(Math.min(20, quantity + 1))}>
            +
          </Button>
          <span className="flex-1" />
          <Button size="lg" variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button
            size="lg"
            onClick={() => {
              if (!valid) return setTried(true);
              onAdd({ key: `${item.id}-${Date.now()}`, item, quantity, options: picked, note: note.trim() });
            }}
          >
            Add · {formatMoney(lineTotal)}
          </Button>
        </div>
      }
    >
      <div className="flex flex-col gap-5">
        {item.video_url ? (
          <video src={item.video_url} poster={item.image_url ?? undefined} controls muted playsInline preload="metadata" aria-label={item.name} className="max-h-96 w-full rounded-[var(--radius-card)] bg-black" />
        ) : item.image_url ? (
          <img src={item.image_url} alt={item.name} className="max-h-72 w-full rounded-[var(--radius-card)] object-cover" />
        ) : null}
        {item.description ? <p className="text-lg text-ink">{item.description}</p> : null}
        {item.ingredients.length ? (
          <p className="text-muted">
            <span className="font-semibold text-ink">Ingredients: </span>
            {item.ingredients.join(", ")}
          </p>
        ) : null}
        {item.allergens.length ? (
          <p className="rounded-lg bg-warn-bg px-3 py-2 font-medium text-warn">
            Contains {item.allergens.join(", ").replace(/_/g, " ")}. Tell us about any allergy in your message.
          </p>
        ) : null}
        {groups.map((g) => {
          const short = tried && count(g) < g.min_select;
          return (
            <fieldset key={g.id} className={short ? "rounded-lg ring-2 ring-crit ring-offset-4 ring-offset-surface" : undefined}>
              <legend className="mb-2 font-semibold text-ink">
                {g.name}{" "}
                {g.min_select ? (
                  <Badge tone={short ? "crit" : "warn"}>Required{g.max_select > 1 ? `, choose ${g.min_select}–${g.max_select}` : ""}</Badge>
                ) : (
                  <span className="font-normal text-muted">(optional{g.max_select > 1 ? `, up to ${g.max_select}` : ""})</span>
                )}
              </legend>
              <div className="flex flex-wrap gap-2">
                {g.options.filter((o) => o.is_available).map((o) => (
                  <Button key={o.id} size="lg" variant={picked.includes(o.id) ? "primary" : "secondary"} aria-pressed={picked.includes(o.id)} onClick={() => toggle(g, o.id)}>
                    {o.name}
                    {o.price_delta.amount_minor ? ` +${formatMoney(o.price_delta)}` : ""}
                  </Button>
                ))}
              </div>
              {short ? <p className="mt-2 font-medium text-crit">Please choose your {g.name.toLowerCase()}.</p> : null}
            </fieldset>
          );
        })}
        <Field label="Message to the kitchen (optional)">
          {(p) => (
            <Textarea {...p} maxLength={200} placeholder="For example: no onion, or an allergy we should know about" value={note} onChange={(e) => setNote(e.target.value)} />
          )}
        </Field>
        <div className="-mt-3 flex flex-wrap gap-2">
          {QUICK_NOTES.map((q) => (
            <Button key={q} size="sm" variant="ghost" onClick={() => addQuick(q)}>
              + {q}
            </Button>
          ))}
        </div>
      </div>
    </Dialog>
  );
}

/** The server prices the cart; the guest confirms that exact total. */
function ReviewDialog({ cart, setCart, onClose, onOrdered }: { cart: CartLine[]; setCart: (c: CartLine[]) => void; onClose: () => void; onOrdered: () => void }) {
  const [instructions, setInstructions] = useState("");
  const lines = useMemo(
    () => cart.map((l) => ({ menu_item_id: l.item.id, quantity: l.quantity, modifier_option_ids: l.options, note: l.note || null })),
    [cart],
  );
  const quote = useQuery({
    queryKey: ["quote", JSON.stringify(lines)],
    queryFn: () => ok(api.POST("/api/v1/guest/orders/quote", { body: { lines } })),
    enabled: lines.length > 0,
  });
  const place = useMutation({
    mutationFn: (q: Quote) => ok(api.POST("/api/v1/guest/orders", { body: { lines, payment_method: "room_charge", quoted_total: q.total, special_instructions: instructions.trim() || null } })),
    onSuccess: onOrdered,
  });
  return (
    <Dialog
      open
      onClose={onClose}
      size="lg"
      title="Your order"
      description="Charged to your room. Large orders may need the hotel's approval before the kitchen starts."
      footer={
        <>
          <Button size="lg" variant="secondary" onClick={onClose}>
            Keep browsing
          </Button>
          <Button size="lg" disabled={!quote.data || cart.length === 0} loading={place.isPending} onClick={() => quote.data && place.mutate(quote.data)}>
            {quote.data ? `Place order · ${formatMoney(quote.data.total)}` : "Pricing…"}
          </Button>
        </>
      }
    >
      <ul className="divide-y divide-line">
        {(quote.data?.lines ?? []).map((l, i) => (
          <li key={i} className="flex items-center justify-between gap-3 py-3">
            <span className="text-ink">
              {l.quantity}× {l.name}
              {l.modifiers.length ? <span className="block text-sm text-muted">{l.modifiers.map((m) => m.name).join(", ")}</span> : null}
            </span>
            <span className="flex items-center gap-3">
              <span className="tabular-nums">{formatMoney(l.line_total)}</span>
              <Button size="sm" variant="ghost" onClick={() => setCart(cart.filter((_, n) => n !== i))}>
                Remove
              </Button>
            </span>
          </li>
        ))}
      </ul>
      {quote.data?.service?.amount_minor ? (
        <p className="flex justify-between py-2 text-muted">
          <span>Service for the staff ({quote.data.service_bp / 100}%), included in the total</span>
          <span>{formatMoney(quote.data.service)}</span>
        </p>
      ) : null}
      {quote.data?.fee.amount_minor ? (
        <p className="flex justify-between py-2 text-muted">
          <span>Room-service fee</span>
          <span>{formatMoney(quote.data.fee)}</span>
        </p>
      ) : null}
      <Field label="Anything we should know? (optional)" className="mt-3">
        {(p) => <Textarea {...p} maxLength={500} value={instructions} onChange={(e) => setInstructions(e.target.value)} />}
      </Field>
      {quote.error ? <ErrorNotice error={quote.error} className="mt-3" /> : null}
      {place.error ? <ErrorNotice error={place.error} className="mt-3" /> : null}
    </Dialog>
  );
}

const STEPS = ["NEW", "ACCEPTED", "PREPARING", "READY", "PICKED_UP", "DELIVERED"];
const STEP_LABEL: Record<string, string> = {
  PENDING_APPROVAL: "Waiting for the hotel to confirm",
  NEW: "Received",
  ACCEPTED: "Accepted by the kitchen",
  PREPARING: "Being prepared",
  READY: "Ready, on its way soon",
  ASSIGNED: "Ready, on its way soon",
  PICKED_UP: "On its way to you",
  DELIVERED: "Delivered",
  CLOSED: "Delivered",
  DECLINED: "Not accepted",
  CANCELLED: "Cancelled",
};

// Guest feedback (D98): one rating per delivered order, finished request and stay.
type Subject = "order" | "request" | "stay";

function useFeedback() {
  return useQuery({ queryKey: ["feedback"], queryFn: () => ok(api.GET("/api/v1/guest/feedback")) });
}

function rated(
  list: { subject: string; rating: number; order_id?: string | null; request_id?: string | null }[] | undefined,
  subject: Subject,
  id?: string,
) {
  return (list ?? []).find((f) => f.subject === subject && (subject === "stay" || f.order_id === id || f.request_id === id));
}

function Stars({ value, onPick, size = "md", label }: { value: number; onPick?: (n: number) => void; size?: "md" | "lg"; label: string }) {
  return (
    <div role={onPick ? "radiogroup" : "img"} aria-label={onPick ? label : `${label}: ${value} of 5 stars`} className="flex gap-1">
      {[1, 2, 3, 4, 5].map((n) => {
        const on = n <= value;
        const star = (
          <svg viewBox="0 0 24 24" className={size === "lg" ? "size-11" : "size-8"} aria-hidden>
            <path
              d="M12 2.8l2.8 5.8 6.3.9-4.6 4.4 1.1 6.3L12 17.2l-5.6 3 1.1-6.3L2.9 9.5l6.3-.9z"
              fill={on ? "#f5b642" : "none"}
              stroke={on ? "#e09a1a" : "currentColor"}
              strokeWidth="1.6"
              strokeLinejoin="round"
            />
          </svg>
        );
        return onPick ? (
          <button key={n} type="button" role="radio" aria-checked={n === value} aria-label={`${n} star${n > 1 ? "s" : ""}`} onClick={() => onPick(n)} className="text-muted transition active:scale-90">
            {star}
          </button>
        ) : (
          <span key={n} className="text-muted">
            {star}
          </span>
        );
      })}
    </div>
  );
}

/** "How was it?" with five tappable stars; a tap opens a short form for an optional comment. */
function RateIt({ subject, id, prompt }: { subject: Subject; id?: string; prompt: string }) {
  const feedback = useFeedback();
  const done = rated(feedback.data?.data, subject, id);
  const [picked, setPicked] = useState(0);
  if (feedback.isLoading) return null;
  if (done) {
    return (
      <div className="mt-3 flex items-center gap-2 text-sm text-muted">
        <Stars value={done.rating} label="Your rating" /> Thank you for your feedback.
      </div>
    );
  }
  return (
    <div className="mt-3 flex flex-wrap items-center gap-3 rounded-xl bg-surface-2 px-4 py-3">
      <span className="text-base font-medium text-ink">{prompt}</span>
      <Stars value={picked} onPick={setPicked} label={prompt} />
      {picked ? <FeedbackDialog subject={subject} id={id} rating={picked} onClose={() => setPicked(0)} /> : null}
    </div>
  );
}

function FeedbackDialog({ subject, id, rating: initial, onClose }: { subject: Subject; id?: string; rating: number; onClose: () => void }) {
  const qc = useQueryClient();
  const [rating, setRating] = useState(initial);
  const [comment, setComment] = useState("");
  const send = useMutation({
    mutationFn: () =>
      ok(
        api.POST("/api/v1/guest/feedback", {
          body: {
            subject,
            order_id: subject === "order" ? id : null,
            request_id: subject === "request" ? id : null,
            rating,
            comment: comment.trim() || null,
          },
        }),
      ),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ["feedback"] });
      onClose();
    },
  });
  return (
    <Dialog open onClose={onClose} title={rating >= 4 ? "Glad you enjoyed it" : "Thank you for telling us"} description="Your rating goes to the hotel's managers.">
      <div className="flex flex-col items-center gap-4">
        <Stars value={rating} onPick={setRating} size="lg" label="Your rating" />
        <Field label={rating <= 2 ? "What went wrong? (optional)" : "Anything to add? (optional)"} className="w-full">
          {(p) => <Textarea {...p} rows={3} maxLength={500} value={comment} onChange={(e) => setComment(e.target.value)} />}
        </Field>
        {send.error ? <ErrorNotice error={send.error} /> : null}
        <div className="flex w-full justify-end gap-2">
          <Button size="lg" variant="secondary" onClick={onClose}>
            Back
          </Button>
          <Button size="lg" loading={send.isPending} onClick={() => send.mutate()}>
            Send
          </Button>
        </div>
      </div>
    </Dialog>
  );
}

function OrdersTab() {
  const orders = useQuery({ queryKey: ["orders"], queryFn: () => ok(api.GET("/api/v1/guest/orders")), refetchInterval: 30_000 });
  const list = orders.data?.data ?? [];
  return (
    <section className="flex max-w-3xl flex-col gap-4">
      <h1 className="font-display text-3xl font-semibold text-ink">Your orders</h1>
      {orders.isLoading ? <Spinner className="mx-auto size-8 text-muted" /> : null}
      {!orders.isLoading && list.length === 0 ? <p className="rounded-[var(--radius-card)] border border-line bg-surface p-10 text-center text-lg text-muted">No orders yet. Anything you order appears here with its progress.</p> : null}
      {list.map((o) => {
        const at = Math.max(0, STEPS.indexOf(o.status === "ASSIGNED" ? "READY" : o.status === "CLOSED" ? "DELIVERED" : o.status));
        const stopped = ["DECLINED", "CANCELLED"].includes(o.status);
        return (
          <article key={o.id} className="rounded-[var(--radius-card)] border border-line bg-surface p-5">
            <div className="flex justify-between gap-3">
              <p className="font-display text-lg font-semibold">Order #{o.number}</p>
              <p className="text-lg font-semibold tabular-nums">{formatMoney(o.total)}</p>
            </div>
            <Badge tone={stopped ? "crit" : o.status === "PENDING_APPROVAL" ? "warn" : "info"} className="mt-2 text-sm">
              {STEP_LABEL[o.status] ?? o.status}
            </Badge>
            {!stopped && o.status !== "PENDING_APPROVAL" ? (
              <div className="mt-3 flex gap-1" aria-hidden>
                {STEPS.map((s, i) => (
                  <span key={s} className={cn("h-2 flex-1 rounded-full", i <= at ? "bg-blue" : "bg-line")} />
                ))}
              </div>
            ) : null}
            {o.decline_reason ? <p className="mt-2 text-sm text-muted">{o.decline_reason}</p> : null}
            <p className="mt-2 text-sm text-muted">{o.items.map((i) => `${i.quantity}× ${i.name}`).join(", ")}</p>
            {o.placed_on && o.placed_on !== "tablet" ? <p className="mt-1 text-sm text-muted">{o.placed_on === "phone" ? "Ordered from a phone" : "Ordered by the staff"}</p> : null}
            {o.status === "DELIVERED" || o.status === "CLOSED" ? <RateIt subject="order" id={o.id} prompt="How was it?" /> : null}
          </article>
        );
      })}
    </section>
  );
}

// Service requests (D93): towels, cleaning, a repair or a wake-up call, sent to the team.
const REQUESTS: { kind: RequestKind; icon: IconName; label: string; hint: string; time?: "wake" | "checkout" }[] = [
  { kind: "towels", icon: "layers", label: "Fresh towels", hint: "How many, bath or hand towels?" },
  { kind: "toiletries", icon: "sparkle", label: "Toiletries", hint: "Soap, shampoo, toothbrush…" },
  { kind: "pillows", icon: "bed", label: "Pillows or blankets", hint: "What would you like?" },
  { kind: "cleaning", icon: "check", label: "Clean my room", hint: "A good time, or anything to skip?" },
  { kind: "turndown", icon: "moon", label: "Turndown", hint: "Anything we should know?" },
  { kind: "maintenance", icon: "settings", label: "Something is broken", hint: "What isn't working?" },
  { kind: "wake_up", icon: "sun", label: "Wake-up call", hint: "Anything else?", time: "wake" },
  { kind: "late_checkout", icon: "calendar", label: "Late checkout", hint: "Reception will confirm availability.", time: "checkout" },
  { kind: "luggage", icon: "briefcase", label: "Help with luggage", hint: "When should we come?" },
  { kind: "other", icon: "plus", label: "Something else", hint: "Tell us what you need." },
];
const REQUEST_LABEL = Object.fromEntries(REQUESTS.map((r) => [r.kind, r.label])) as Record<string, string>;
const REQUEST_STATUS: Record<string, { label: string; tone: "info" | "warn" | "good" | "crit" | "neutral" }> = {
  open: { label: "Sent", tone: "warn" },
  acknowledged: { label: "Seen by the team", tone: "info" },
  in_progress: { label: "On the way", tone: "info" },
  done: { label: "Done", tone: "good" },
  cancelled: { label: "Cancelled", tone: "neutral" },
};

/** The next time the clock shows hh:mm (the tablet is in the hotel, so local time is hotel time). */
function nextAt(hhmm: string): string | null {
  const [h, m] = hhmm.split(":").map(Number);
  if (h === undefined || m === undefined || Number.isNaN(h) || Number.isNaN(m)) return null;
  const d = new Date();
  d.setHours(h, m, 0, 0);
  if (d.getTime() < Date.now() - 60_000) d.setDate(d.getDate() + 1);
  return d.toISOString();
}

function RequestsTab() {
  const qc = useQueryClient();
  const list = useQuery({ queryKey: ["requests"], queryFn: () => ok(api.GET("/api/v1/guest/requests")), refetchInterval: 30_000 });
  const [asking, setAsking] = useState<(typeof REQUESTS)[number] | null>(null);
  const [sent, setSent] = useState<string | null>(null);
  const cancel = useMutation({
    mutationFn: (id: string) => ok(api.POST("/api/v1/guest/requests/{request_id}/cancel", { params: { path: { request_id: id } } })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["requests"] }),
  });
  const rows = list.data?.data ?? [];
  return (
    <section className="flex flex-col gap-6">
      <div>
        <h1 className="font-display text-3xl font-semibold text-ink">How can we help?</h1>
        <p className="mt-1 text-lg text-muted">Tap what you need and the team is told straight away.</p>
      </div>
      {sent ? (
        <p role="status" className="rounded-lg bg-good-bg px-4 py-3 text-good">
          {sent}
        </p>
      ) : null}
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 lg:grid-cols-5">
        {REQUESTS.map((r) => (
          <button
            key={r.kind}
            type="button"
            onClick={() => { setSent(null); setAsking(r); }}
            className="flex min-h-32 flex-col justify-between gap-3 rounded-3xl border border-line bg-surface p-5 text-left text-lg font-semibold text-ink shadow-card transition hover:border-blue active:scale-[0.98]"
          >
            <span className="flex size-11 items-center justify-center rounded-xl bg-tint text-blue">
              <Icon name={r.icon} className="size-6" />
            </span>
            {r.label}
          </button>
        ))}
      </div>
      <div>
        <h3 className="mb-3 font-display text-lg font-semibold text-ink">Your requests</h3>
        {list.isLoading ? <Spinner className="mx-auto size-8 text-muted" /> : null}
        {!list.isLoading && rows.length === 0 ? <p className="text-muted">Nothing requested yet.</p> : null}
        {cancel.error ? <ErrorNotice error={cancel.error} className="mb-3" /> : null}
        <ul className="flex flex-col gap-3">
          {rows.map((r) => {
            const st = REQUEST_STATUS[r.status] ?? { label: r.status, tone: "neutral" as const };
            return (
              <li key={r.id} className="flex flex-wrap items-center justify-between gap-3 rounded-[var(--radius-card)] border border-line bg-surface p-4">
                <div>
                  <p className="font-semibold text-ink">
                    {REQUEST_LABEL[r.kind] ?? r.kind}
                    {r.due_at ? <span className="font-normal text-muted"> · {formatTime(r.due_at)}</span> : null}
                  </p>
                  {r.note ? <p className="text-sm text-muted">{r.note}</p> : null}
                  <p className="text-xs text-muted">Asked at {formatTime(r.created_at)}</p>
                  {r.status === "done" ? <RateIt subject="request" id={r.id} prompt="How did we do?" /> : null}
                </div>
                <div className="flex items-center gap-3">
                  <Badge tone={st.tone} className="text-sm">
                    {st.label}
                  </Badge>
                  {r.status === "open" ? (
                    <Button variant="ghost" loading={cancel.isPending && cancel.variables === r.id} onClick={() => cancel.mutate(r.id)}>
                      Cancel
                    </Button>
                  ) : null}
                </div>
              </li>
            );
          })}
        </ul>
      </div>
      {asking ? (
        <AskDialog
          request={asking}
          onClose={() => setAsking(null)}
          onSent={(label) => {
            setAsking(null);
            setSent(`${label}: sent. We'll be with you soon.`);
            void qc.invalidateQueries({ queryKey: ["requests"] });
          }}
        />
      ) : null}
    </section>
  );
}

function AskDialog({ request, onClose, onSent }: { request: (typeof REQUESTS)[number]; onClose: () => void; onSent: (label: string) => void }) {
  const [note, setNote] = useState("");
  const [time, setTime] = useState(request.time === "checkout" ? "12:00" : "07:00");
  const send = useMutation({
    mutationFn: () =>
      ok(
        api.POST("/api/v1/guest/requests", {
          body: { kind: request.kind, note: note.trim() || null, due_at: request.time ? nextAt(time) : null },
        }),
      ),
    onSuccess: () => onSent(request.label),
  });
  return (
    <Dialog open onClose={onClose} title={request.label} description={request.time === "checkout" ? request.hint : undefined}>
      <div className="flex flex-col gap-4">
        {request.time ? (
          <Field label={request.time === "wake" ? "Wake me at" : "Check out at"}>
            {(p) => <Input {...p} type="time" value={time} onChange={(e) => setTime(e.target.value)} className="text-2xl" />}
          </Field>
        ) : null}
        <Field label="Note (optional)" hint={request.hint}>
          {(p) => <Textarea {...p} rows={3} maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} />}
        </Field>
        {send.error ? <ErrorNotice error={send.error} /> : null}
        <div className="flex justify-end gap-2">
          <Button size="lg" variant="secondary" onClick={onClose}>
            Back
          </Button>
          <Button size="lg" loading={send.isPending} onClick={() => send.mutate()}>
            Send request
          </Button>
        </div>
      </div>
    </Dialog>
  );
}

function BillTab() {
  const folio = useQuery({ queryKey: ["folio"], queryFn: () => ok(api.GET("/api/v1/guest/folio")) });
  const f = folio.data;
  if (!f) return <Spinner className="m-10 size-8 text-muted" />;
  const totals = f.totals as Record<string, components["schemas"]["Money"] | undefined>;
  const rows: [string, string][] = [
    ["Accommodation", "accommodation"],
    ["Food & beverage", "food_and_beverage"],
    ["Other", "other"],
    ["Paid", "paid"],
  ];
  return (
    <section className="max-w-2xl">
      <h1 className="mb-4 font-display text-3xl font-semibold text-ink">Your bill</h1>
      <div className="rounded-[var(--radius-card)] border border-line bg-surface p-6">
        <dl className="space-y-3 text-lg">
          {rows.map(([label, key]) =>
            totals[key] ? (
              <div key={key} className="flex justify-between">
                <dt className="text-muted">{label}</dt>
                <dd className="tabular-nums">{formatMoney(totals[key])}</dd>
              </div>
            ) : null,
          )}
          <div className="flex justify-between border-t border-line pt-3 text-xl font-semibold">
            <dt>Balance</dt>
            <dd className="tabular-nums">{formatMoney(totals.balance)}</dd>
          </div>
        </dl>
        {totals.tips?.amount_minor ? (
          <p className="mt-4 text-sm text-muted">Tips of {formatMoney(totals.tips)} go to the staff and are not part of your bill.</p>
        ) : null}
      </div>
      <p className="mt-4 text-center text-muted">You settle your bill at reception when you check out. If you enjoyed your stay, you can leave the team a tip of your choice when you pay.</p>
    </section>
  );
}

function InfoTab() {
  const info = useQuery({ queryKey: ["info"], queryFn: () => ok(api.GET("/api/v1/guest/info")) });
  // Guest terms and privacy notice for the hotel's country (D70); plain text, never HTML.
  const legal = useQuery({ queryKey: ["guest-legal"], queryFn: () => ok(api.GET("/api/v1/guest/legal")) });
  const i = info.data;
  if (!i) return <Spinner className="m-10 size-8 text-muted" />;
  return (
    <section className="max-w-2xl">
      <div className="flex flex-col gap-2 rounded-[var(--radius-card)] border border-line bg-surface p-6 text-lg">
        <h2 className="font-display text-2xl font-semibold">{i.hotel_name}</h2>
        <p>Checkout by {i.checkout_time.slice(0, 5)}</p>
        {i.wifi_name ? <p>Wi-Fi: {i.wifi_name}</p> : null}
        {i.phone ? <p>Reception: {i.phone}</p> : null}
        {i.email ? <p>Email: {i.email}</p> : null}
      </div>
      <div className="mt-3 rounded-[var(--radius-card)] border border-line bg-surface p-5">
        <h3 className="font-display text-xl font-semibold text-ink">How is your stay?</h3>
        <RateIt subject="stay" prompt="Rate your stay" />
      </div>
      {i.pages.map((p, n) => (
        <details key={n} className="mt-3 rounded-[var(--radius-card)] border border-line bg-surface p-5 text-lg" open={i.pages.length === 1}>
          <summary className="min-h-12 cursor-pointer font-display text-xl font-semibold">{p.title}</summary>
          <p className="mt-3 whitespace-pre-line text-ink">{p.body}</p>
        </details>
      ))}
      {legal.data?.data.map((d) => (
        <details key={d.id} className="mt-3 rounded-[var(--radius-card)] border border-line bg-surface p-5 text-base">
          <summary className="min-h-12 cursor-pointer font-display text-lg font-semibold text-muted">{d.title}</summary>
          <p className="mt-3 whitespace-pre-line text-ink">{d.body}</p>
        </details>
      ))}
    </section>
  );
}
