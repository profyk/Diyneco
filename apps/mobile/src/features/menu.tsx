/** The menu with photos, videos, ingredients and allergens, and the order when one can be placed. */
import { orderText, type OrderText } from "@words/ordering/text";
import { Image } from "expo-image";
import { useVideoPlayer, VideoView } from "expo-video";
import { useEffect, useMemo, useRef, useState } from "react";
import { Modal, Pressable, View } from "react-native";

import { ApiProblem, call, newKey, problemText, type Schemas } from "@/lib/api";
import { formatMoney } from "@/lib/money";
import { useSession } from "@/lib/session";
import { Button, Card, Chip, Input, Loading, Notice, Row, Screen, Stepper, Strip, T, useColours, Wrap } from "@/ui";

type Menu = Schemas["GuestMenu"];
type Item = Schemas["GuestMenuItem"];
type Group = Schemas["ModifierGroupOut"];
type Quote = Schemas["Quote"];
type Line = { item: Item; quantity: number; options: string[]; note: string };
export type Ordering = { path: string; quote: string; kind: "room" | "table"; confirmed: boolean; onPlaced: () => void };

export function ServiceNote({ rule, t }: { rule: Schemas["GratuityOut"]; t: OrderText }) {
  if (rule.mode === "off") return null;
  return <Card><T kind="muted">{rule.mode === "included" ? t.service_included.replace("{p}", String(rule.percent_bp / 100)) : t.service_none}</T></Card>;
}

export function MenuView({ menu, ordering }: { menu: Menu; ordering?: Ordering }) {
  const { locale } = useSession();
  const t = orderText(locale);
  const categories = [...menu.categories].sort((a, b) => Number(a.section === "drinks") - Number(b.section === "drinks"));
  const [category, setCategory] = useState("");
  const [open, setOpen] = useState<Item | null>(null);
  const [cart, setCart] = useState<Line[]>([]);
  const [review, setReview] = useState(false);
  const current = categories.find((c) => c.id === category) ?? categories[0];
  const count = cart.reduce((n, l) => n + l.quantity, 0);
  return (
    <View style={{ gap: 14 }}>
      <ServiceNote rule={menu.service} t={t} />
      {count && ordering ? <Button icon="basket-outline" title={`${t.review_order} · ${count}`} onPress={() => setReview(true)} /> : null}
      <Strip>
        {categories.map((c) => <Chip key={c.id} title={c.name} on={c.id === current?.id} onPress={() => setCategory(c.id)} />)}
      </Strip>
      {current?.items.map((item) => (
        <Card key={item.id} label={`${item.name}, ${formatMoney(item.price, locale)}`} onPress={() => setOpen(item)}>
          <View style={{ flexDirection: "row", gap: 14, opacity: item.available_now ? 1 : 0.55 }}>
            <View style={{ flex: 1, gap: 4 }}>
              <T kind="strong">{item.name}</T>
              {item.description ? <T kind="muted" numberOfLines={2}>{item.description}</T> : null}
              {item.dietary_tags.length ? <T kind="small">{item.dietary_tags.join(" · ").replace(/_/g, " ")}</T> : null}
              <T kind="strong">{formatMoney(item.price, locale)}</T>
              {item.available_now ? null : <T kind="small">{t.not_available}</T>}
            </View>
            {item.image_url ? <Image source={item.image_url} style={{ width: 92, height: 92, borderRadius: 12 }} contentFit="cover" accessible={false} /> : null}
          </View>
        </Card>
      ))}
      {open ? <ItemSheet item={open} t={t} canOrder={Boolean(ordering) && open.available_now} onClose={() => setOpen(null)} onAdd={(l) => { setCart([...cart, l]); setOpen(null); }} /> : null}
      {review && ordering ? <Review cart={cart} setCart={setCart} t={t} ordering={ordering} onClose={() => setReview(false)} onPlaced={() => { setCart([]); setReview(false); ordering.onPlaced(); }} /> : null}
    </View>
  );
}

function Clip({ url, label }: { url: string; label: string }) {
  const player = useVideoPlayer(url, (p) => { p.muted = true; p.loop = true; });
  return <VideoView player={player} accessibilityLabel={label} style={{ width: "100%", height: 240, borderRadius: 16, backgroundColor: "#000" }} contentFit="contain" />;
}

function ItemSheet({ item, t, canOrder, onClose, onAdd }: { item: Item; t: OrderText; canOrder: boolean; onClose: () => void; onAdd: (l: Line) => void }) {
  const { locale } = useSession();
  const c = useColours();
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
  const add = () => (groups.some((g) => chosen(g) < g.min_select) ? setTried(true) : onAdd({ item, quantity, options: picked, note: note.trim() }));
  return (
    <Modal visible animationType="slide" presentationStyle="pageSheet" onRequestClose={onClose}>
      <Screen footer={canOrder ? <Button title={t.add} onPress={add} /> : undefined}>
        <Button tone="plain" title={t.close} onPress={onClose} />
        {item.video_url ? <Clip url={item.video_url} label={item.name} /> : item.image_url ? <Image source={item.image_url} accessibilityLabel={item.name} style={{ width: "100%", height: 240, borderRadius: 16 }} contentFit="cover" /> : null}
        <T kind="title">{item.name}</T>
        <T kind="heading">{formatMoney(item.price, locale)}</T>
        {item.description ? <T>{item.description}</T> : null}
        {item.ingredients.length ? <T kind="muted">{t.ingredients}: {item.ingredients.join(", ")}</T> : null}
        {item.allergens.length ? <Notice tone="warn" text={`${t.contains}: ${item.allergens.join(", ").replace(/_/g, " ")}`} /> : null}
        {canOrder ? (
          <>
            {groups.map((g) => (
              <View key={g.id} style={{ gap: 8 }}>
                <T kind="strong" style={tried && chosen(g) < g.min_select ? { color: c.crit } : undefined}>{g.name} ({g.min_select ? t.required : t.optional})</T>
                <Wrap>
                  {g.options.filter((o) => o.is_available).map((o) => (
                    <Chip key={o.id} on={picked.includes(o.id)} title={`${o.name}${o.price_delta.amount_minor ? ` +${formatMoney(o.price_delta, locale)}` : ""}`} onPress={() => toggle(g, o.id)} />
                  ))}
                </Wrap>
              </View>
            ))}
            <Input label={t.note_kitchen} value={note} onChangeText={setNote} maxLength={200} multiline />
            <Stepper label={item.name} value={quantity} min={1} max={20} onChange={setQuantity} />
          </>
        ) : null}
      </Screen>
    </Modal>
  );
}

/** The server prices the order; the guest confirms exactly that total, service included. */
function Review({ cart, setCart, t, ordering, onClose, onPlaced }: { cart: Line[]; setCart: (c: Line[]) => void; t: OrderText; ordering: Ordering; onClose: () => void; onPlaced: () => void }) {
  const { locale } = useSession();
  const c = useColours();
  const [quote, setQuote] = useState<Quote | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const lines = useMemo(() => cart.map((l) => ({ menu_item_id: l.item.id, quantity: l.quantity, modifier_option_ids: l.options, note: l.note || null })), [cart]);
  const key = useRef(""); // one key for this order at this price: trying again cannot order twice
  useEffect(() => {
    let live = true;
    setQuote(null);
    setProblem(null);
    call<Quote>("POST", ordering.quote, { lines })
      .then((q) => {
        if (!live) return;
        key.current = newKey();
        setQuote(q);
      })
      .catch((e) => live && setProblem(problemText(e)));
    return () => {
      live = false;
    };
  }, [lines, ordering.quote]);
  const remove = (i: number) => {
    const left = cart.filter((_, n) => n !== i);
    setCart(left);
    if (!left.length) onClose();
  };
  const place = async () => {
    if (!quote) return;
    setBusy(true);
    setProblem(null);
    try {
      const body = { lines, quoted_total: quote.total };
      await call("POST", ordering.path, ordering.kind === "room" ? { ...body, payment_method: "room_charge" } : body, { key: key.current });
      onPlaced();
    } catch (e) {
      if (e instanceof ApiProblem && e.code === "PRICE_CHANGED" && e.details.quote) {
        key.current = newKey();
        setQuote(e.details.quote as Quote);
      }
      setProblem(problemText(e));
      setBusy(false);
    }
  };
  return (
    <Modal visible animationType="slide" presentationStyle="pageSheet" onRequestClose={onClose}>
      <Screen footer={<Button busy={busy} disabled={!quote} title={quote ? `${t.place_order} · ${formatMoney(quote.total, locale)}` : "…"} onPress={place} />}>
        <Button tone="plain" title={t.close} onPress={onClose} />
        <T kind="title">{t.your_order}</T>
        <T kind="muted">{ordering.kind === "room" ? t.charged_room : t.added_table}</T>
        <Notice text={problem} />
        {!quote && !problem ? <Loading /> : null}
        <Card>
          {cart.map((l, i) => (
            <View key={i} style={{ gap: 2 }}>
              <Row label={`${l.quantity}× ${l.item.name}`} value={formatMoney(quote?.lines[i]?.line_total, locale)} />
              {quote?.lines[i]?.modifiers.length ? <T kind="small">{quote.lines[i].modifiers.map((m) => m.name).join(", ")}</T> : null}
              <Pressable accessibilityRole="button" accessibilityLabel={`${t.remove}: ${l.item.name}`} hitSlop={10} onPress={() => remove(i)}><T kind="small" style={{ color: c.crit }}>{t.remove}</T></Pressable>
            </View>
          ))}
          {quote?.service.amount_minor ? <Row label={`${t.service} (${quote.service_bp / 100}%)`} value={formatMoney(quote.service, locale)} /> : null}
          {quote?.fee.amount_minor ? <Row label={t.room_fee} value={formatMoney(quote.fee, locale)} /> : null}
          {quote ? <Row strong label={t.total} value={formatMoney(quote.total, locale)} /> : null}
        </Card>
        {ordering.confirmed ? <T kind="muted">{t.waiter_confirms}</T> : null}
        {cart.some((l) => l.item.is_alcohol) ? <T kind="muted">{t.alcohol_note}</T> : null}
      </Screen>
    </Modal>
  );
}
