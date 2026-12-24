"use client";

import type { components } from "@diyneco/api-client";
import { Dialog } from "@diyneco/shared-ui";
import { useEffect, useMemo, useRef, useState } from "react";

import { formatMoney } from "../api";
import { ApiProblem, call, problemText } from "../client";
import type { Locale } from "../i18n";
import { card, primary, Problem, Row, secondary, ServiceNote } from "./parts";
import { orderText, type OrderText } from "./text";

export type Menu = components["schemas"]["GuestMenu"];
type Item = components["schemas"]["GuestMenuItem"];
type Group = components["schemas"]["ModifierGroupOut"];
type Quote = components["schemas"]["Quote"];
type Line = { item: Item; quantity: number; options: string[]; note: string };

/** Where an order goes. Without it the menu is for reading only. */
export type Ordering = {
  path: string;
  quote: string;
  kind: "room" | "table";
  confirmed: boolean; // the waiter confirms first
  onPlaced: () => void;
};

/** The menu with photos, videos, ingredients and allergens, and a cart when ordering is open. */
export function MenuView({ menu, locale, ordering }: { menu: Menu; locale: Locale; ordering?: Ordering }) {
  const t = orderText(locale);
  // Food first, then drinks; within each, the order the property chose.
  const categories = [...menu.categories].sort((a, b) => Number(a.section === "drinks") - Number(b.section === "drinks"));
  const [category, setCategory] = useState(categories[0]?.id ?? "");
  const [open, setOpen] = useState<Item | null>(null);
  const [cart, setCart] = useState<Line[]>([]);
  const [review, setReview] = useState(false);
  const current = categories.find((c) => c.id === category) ?? categories[0];
  const count = cart.reduce((n, l) => n + l.quantity, 0);
  return (
    <div className="grid gap-4 pb-24">
      <ServiceNote rule={menu.service} t={t} />
      <nav aria-label={t.menu} className="flex gap-2 overflow-x-auto pb-1">
        {categories.map((c) => (
          <button key={c.id} type="button" aria-current={c.id === current?.id} onClick={() => setCategory(c.id)} className={`min-h-11 shrink-0 rounded-full px-4 font-medium ${c.id === current?.id ? "bg-blue text-white" : "bg-surface-2 text-ink"}`}>
            {c.name}
          </button>
        ))}
      </nav>
      <ul className="grid gap-3 sm:grid-cols-2">
        {current?.items.map((item) => (
          <li key={item.id}>
            <button type="button" onClick={() => setOpen(item)} className={`flex h-full w-full gap-4 text-left ${card} ${item.available_now ? "" : "opacity-60"}`}>
              <span className="min-w-0 flex-1">
                <span className="block font-semibold">{item.name}</span>
                {item.description ? <span className="mt-1 line-clamp-2 block text-sm text-muted">{item.description}</span> : null}
                {item.dietary_tags.length ? <span className="mt-1 block text-xs text-teal">{item.dietary_tags.join(" · ").replace(/_/g, " ")}</span> : null}
                <span className="mt-2 block font-semibold tabular-nums">{formatMoney(item.price, locale)}</span>
                {!item.available_now ? <span className="text-xs text-muted">{t.not_available}</span> : null}
              </span>
              {item.image_url ? <img src={item.image_url} alt="" loading="lazy" className="size-24 shrink-0 rounded-xl object-cover" /> : null}
            </button>
          </li>
        ))}
      </ul>
      {count && ordering ? (
        <div className="fixed inset-x-4 bottom-4 z-20 mx-auto max-w-2xl">
          <button type="button" className={`${primary} w-full shadow-xl`} onClick={() => setReview(true)}>
            {t.review_order} · {count}
          </button>
        </div>
      ) : null}
      {open ? (
        <ItemDialog item={open} t={t} locale={locale} canOrder={Boolean(ordering) && open.available_now} onClose={() => setOpen(null)} onAdd={(l) => { setCart([...cart, l]); setOpen(null); }} />
      ) : null}
      {review && ordering ? (
        <Review cart={cart} setCart={setCart} t={t} locale={locale} ordering={ordering} onClose={() => setReview(false)} onPlaced={() => { setCart([]); setReview(false); ordering.onPlaced(); }} />
      ) : null}
    </div>
  );
}

function ItemDialog({ item, t, locale, canOrder, onClose, onAdd }: { item: Item; t: OrderText; locale: Locale; canOrder: boolean; onClose: () => void; onAdd: (l: Line) => void }) {
  const groups = item.modifier_groups as unknown as Group[];
  const [quantity, setQuantity] = useState(1);
  const [picked, setPicked] = useState<string[]>([]);
  const [note, setNote] = useState("");
  const [tried, setTried] = useState(false);
  const chosen = (g: Group) => g.options.filter((o) => picked.includes(o.id)).length;
  const toggle = (g: Group, id: string) => {
    if (picked.includes(id)) return setPicked(picked.filter((p) => p !== id));
    if (g.max_select === 1) return setPicked([...picked.filter((p) => !g.options.some((o) => o.id === p)), id]);
    if (chosen(g) < g.max_select) setPicked([...picked, id]);
  };
  return (
    <Dialog
      open
      onClose={onClose}
      title={item.name}
      footer={
        canOrder ? (
          <div className="flex w-full items-center gap-3">
            <button type="button" aria-label="−1" className={secondary} onClick={() => setQuantity(Math.max(1, quantity - 1))}>−</button>
            <span className="w-6 text-center font-semibold tabular-nums">{quantity}</span>
            <button type="button" aria-label="+1" className={secondary} onClick={() => setQuantity(Math.min(20, quantity + 1))}>+</button>
            <button
              type="button"
              className={`${primary} flex-1`}
              onClick={() => (groups.some((g) => chosen(g) < g.min_select) ? setTried(true) : onAdd({ item, quantity, options: picked, note: note.trim() }))}
            >
              {t.add}
            </button>
          </div>
        ) : (
          <button type="button" className={secondary} onClick={onClose}>{t.close}</button>
        )
      }
    >
      <div className="grid gap-4">
        {item.video_url ? (
          // The clip has no speech track to caption: it shows the dish, which the text describes.
          <video src={item.video_url} poster={item.image_url ?? undefined} controls muted playsInline preload="metadata" aria-label={item.name} className="max-h-80 w-full rounded-xl bg-black" />
        ) : item.image_url ? (
          <img src={item.image_url} alt={item.name} className="max-h-72 w-full rounded-xl object-cover" />
        ) : null}
        <p className="text-lg font-semibold tabular-nums">{formatMoney(item.price, locale)}</p>
        {item.description ? <p>{item.description}</p> : null}
        {item.ingredients.length ? <p className="text-sm text-muted"><strong className="text-ink">{t.ingredients}:</strong> {item.ingredients.join(", ")}</p> : null}
        {item.allergens.length ? <p className="rounded-lg bg-warn-bg px-3 py-2 text-sm font-medium text-warn">{t.contains}: {item.allergens.join(", ").replace(/_/g, " ")}</p> : null}
        {canOrder ? (
          <>
            {groups.map((g) => (
              <fieldset key={g.id}>
                <legend className="mb-2 font-semibold">
                  {g.name} <span className={`text-sm font-normal ${tried && chosen(g) < g.min_select ? "text-crit" : "text-muted"}`}>({g.min_select ? t.required : t.optional})</span>
                </legend>
                <div className="flex flex-wrap gap-2">
                  {g.options.filter((o) => o.is_available).map((o) => (
                    <button key={o.id} type="button" aria-pressed={picked.includes(o.id)} onClick={() => toggle(g, o.id)} className={picked.includes(o.id) ? primary : secondary}>
                      {o.name}
                      {o.price_delta.amount_minor ? ` +${formatMoney(o.price_delta, locale)}` : ""}
                    </button>
                  ))}
                </div>
              </fieldset>
            ))}
            <label className="grid gap-1 text-sm">
              {t.note_kitchen}
              <textarea maxLength={200} rows={2} value={note} onChange={(e) => setNote(e.target.value)} className="rounded-lg border border-line bg-surface p-3 text-base" />
            </label>
          </>
        ) : null}
      </div>
    </Dialog>
  );
}

/** The server prices the cart; the guest confirms exactly that total, service included. */
function Review({ cart, setCart, t, locale, ordering, onClose, onPlaced }: { cart: Line[]; setCart: (c: Line[]) => void; t: OrderText; locale: Locale; ordering: Ordering; onClose: () => void; onPlaced: () => void }) {
  const [quote, setQuote] = useState<Quote | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const lines = useMemo(() => cart.map((l) => ({ menu_item_id: l.item.id, quantity: l.quantity, modifier_option_ids: l.options, note: l.note || null })), [cart]);
  // One key for this cart at this price: trying again after a lost answer cannot order twice.
  const key = useRef("");
  useEffect(() => {
    if (!lines.length) return onClose();
    let live = true;
    setQuote(null);
    call<Quote>("POST", ordering.quote, { lines })
      .then((q) => {
        if (!live) return;
        key.current = crypto.randomUUID();
        setQuote(q);
      })
      .catch((e) => live && setProblem(problemText(e)));
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lines, ordering.quote]);
  const place = async () => {
    if (!quote) return;
    setBusy(true);
    setProblem(null);
    try {
      const body = { lines, quoted_total: quote.total };
      await call("POST", ordering.path, ordering.kind === "room" ? { ...body, payment_method: "room_charge" } : body, { idem: key.current });
      onPlaced();
    } catch (e) {
      if (e instanceof ApiProblem && e.code === "PRICE_CHANGED" && e.details.quote) {
        key.current = crypto.randomUUID();
        setQuote(e.details.quote as Quote);
      }
      setProblem(problemText(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog
      open
      onClose={onClose}
      title={t.your_order}
      description={ordering.kind === "room" ? t.charged_room : t.added_table}
      footer={
        <button type="button" disabled={!quote || busy} onClick={place} className={`${primary} w-full`}>
          {quote ? `${t.place_order} · ${formatMoney(quote.total, locale)}` : "…"}
        </button>
      }
    >
      <ul className="divide-y divide-line">
        {(quote?.lines ?? []).map((l, i) => (
          <li key={i} className="flex justify-between gap-3 py-3">
            <span>
              {l.quantity}× {l.name}
              {l.modifiers.length ? <span className="block text-sm text-muted">{l.modifiers.map((m) => m.name).join(", ")}</span> : null}
              <button type="button" className="block text-sm text-crit hover:underline" onClick={() => setCart(cart.filter((_, n) => n !== i))}>{t.remove}</button>
            </span>
            <span className="tabular-nums">{formatMoney(l.line_total, locale)}</span>
          </li>
        ))}
      </ul>
      {quote ? (
        <dl className="mt-3 grid gap-2">
          {quote.service.amount_minor ? <Row label={`${t.service} (${quote.service_bp / 100}%)`} value={formatMoney(quote.service, locale)} /> : null}
          {quote.fee.amount_minor ? <Row label={t.room_fee} value={formatMoney(quote.fee, locale)} /> : null}
          <Row label={t.total} value={formatMoney(quote.total, locale)} strong />
        </dl>
      ) : null}
      {ordering.confirmed ? <p className="mt-3 text-sm text-muted">{t.waiter_confirms}</p> : null}
      {cart.some((l) => l.item.is_alcohol) ? <p className="mt-2 text-sm text-muted">{t.alcohol_note}</p> : null}
      <div className="mt-3"><Problem text={problem} /></div>
    </Dialog>
  );
}
