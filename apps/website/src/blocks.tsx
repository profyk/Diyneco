/**
 * Renders the typed blocks of a page (D83). The API validates every block, so only these
 * types with bounded text ever arrive. Images come from the API's media store.
 */
import { cn, DuskBackdrop, Icon, type IconName } from "@diyneco/shared-ui";
import type { ReactNode } from "react";

import { type Entry, MERCHANT_URL, plans } from "./api";
import { GalleryGrid } from "./Gallery";
import { LeadForm } from "./LeadForm";
import { Markdown } from "./markdown";
import { PricingTable } from "./Pricing";
import { ProductScene } from "./ProductScene";

type Media = Record<string, { url: string; src?: Record<string, string>; alt: string; width: number; height: number }>;
type Cta = { label: string; href: string };
type Block = { type: string; [k: string]: unknown };

export interface BlockContext {
  media: Media;
  locale: string;
  posts: Entry["posts"];
  countries: { code: string; name: string }[];
}

function Img({ id, media, className, sizes = "100vw" }: { id?: unknown; media: Media; className?: string; sizes?: string }) {
  const m = typeof id === "string" ? media[id] : undefined;
  if (!m) return null;
  const srcSet = m.src ? Object.entries(m.src).map(([w, u]) => `${u} ${w}w`).join(", ") : undefined;
  return <img src={m.url} srcSet={srcSet} sizes={sizes} alt={m.alt} width={m.width} height={m.height} loading="lazy" className={className} />;
}

function href(h: string): string {
  // "/signup" and "/sign-in" go to the Merchant app; other links stay on the site.
  if (h === "/signup" || h.startsWith("/signup?")) return `${MERCHANT_URL}${h}`;
  if (h === "/sign-in") return `${MERCHANT_URL}/`;
  return h;
}

function Button({ cta, primary, night }: { cta?: Cta | null; primary?: boolean; night?: boolean }) {
  if (!cta) return null;
  return (
    <a
      href={href(cta.href)}
      className={cn(
        "inline-flex h-12 items-center rounded-full px-6 font-medium transition",
        night
          ? primary
            ? "bg-gold text-night-ink hover:opacity-90"
            : "border border-on-night/45 text-on-night hover:bg-on-night/10"
          : primary
            ? "bg-brand text-on-brand hover:opacity-90"
            : "border border-line bg-surface text-ink hover:bg-surface-2",
      )}
    >
      {cta.label}
    </a>
  );
}

function Section({ children, tint = false }: { children: ReactNode; tint?: boolean }) {
  return (
    <section className={tint ? "border-y border-line bg-surface" : ""}>
      <div className="mx-auto max-w-6xl px-5 py-16 sm:px-6 sm:py-24">{children}</div>
    </section>
  );
}

function Heading({ text, intro }: { text?: unknown; intro?: unknown }) {
  if (!text && !intro) return null;
  return (
    <div className="mb-10 max-w-2xl sm:mb-14">
      {text ? <h2 className="text-balance font-title text-4xl leading-tight text-ink sm:text-5xl">{String(text)}</h2> : null}
      {intro ? <p className="mt-4 text-lg leading-relaxed text-muted">{String(intro)}</p> : null}
    </div>
  );
}

async function render(b: Block, i: number, ctx: BlockContext): Promise<ReactNode> {
  switch (b.type) {
    case "hero": {
      // The home page's picture is the hotel itself; other pages show the picture they name.
      const dusk = b.image_id === "builtin-devices";
      return (
        <section key={i} className="relative isolate overflow-hidden bg-night text-on-night">
          {dusk ? (
            <DuskBackdrop />
          ) : null}
          <div
            className={cn(
              "mx-auto max-w-6xl px-5 sm:px-6",
              dusk ? "pb-72 pt-16 sm:pt-20 md:flex md:min-h-[44rem] md:items-center md:py-24" : "grid items-center gap-12 py-16 lg:py-24",
              !dusk && Boolean(b.image_id) && "lg:grid-cols-[1.05fr_1fr]",
            )}
          >
            <div className="max-w-xl">
              {b.eyebrow ? <p className="font-medium text-gold">{String(b.eyebrow)}</p> : null}
              <h1 className="mt-4 text-balance font-title text-5xl leading-[1.08] sm:text-6xl">{String(b.heading)}</h1>
              {b.subheading ? <p className="mt-6 max-w-md text-lg leading-relaxed text-on-night/90">{String(b.subheading)}</p> : null}
              <div className="mt-9 flex flex-wrap gap-3">
                <Button cta={b.primary as Cta} primary night />
                <Button cta={b.secondary as Cta} night />
              </div>
            </div>
            {dusk ? null : <Img id={b.image_id} media={ctx.media} sizes="(min-width: 1024px) 50vw, 100vw" className="w-full rounded-3xl shadow-float" />}
          </div>
        </section>
      );
    }
    case "features": {
      const items = (b.items as { title: string; body: string; image_id?: string; icon?: IconName }[]) ?? [];
      const pictured = items.filter((it) => it.image_id);
      const plain = items.filter((it) => !it.image_id);
      return (
        <Section key={i}>
          <Heading text={b.heading} intro={b.intro} />
          {pictured.length ? (
            <div className={cn("grid gap-x-8 gap-y-12", pictured.length > 1 && "sm:grid-cols-2", pictured.length === 3 && "lg:grid-cols-3")}>
              {pictured.map((it) => (
                <div key={it.title}>
                  <Img id={it.image_id} media={ctx.media} sizes="(min-width: 1024px) 33vw, (min-width: 640px) 50vw, 100vw" className="aspect-[4/3] w-full rounded-3xl object-cover" />
                  <div className="pt-6">
                    <h3 className="font-title text-2xl text-ink">{it.title}</h3>
                    <p className="mt-2 leading-relaxed text-muted">{it.body}</p>
                  </div>
                </div>
              ))}
            </div>
          ) : null}
          {plain.length ? (
            <dl className={cn("grid gap-x-12 gap-y-10 sm:grid-cols-2 lg:grid-cols-3", pictured.length > 0 && "mt-20")}>
              {plain.map((it) => (
                <div key={it.title} className="border-t border-line pt-5">
                  <dt className="flex items-center gap-3 font-display text-lg font-semibold text-ink">
                    {it.icon ? <Icon name={it.icon} className="size-5 shrink-0 text-blue" /> : null}
                    {it.title}
                  </dt>
                  <dd className="mt-2 leading-relaxed text-muted">{it.body}</dd>
                </div>
              ))}
            </dl>
          ) : null}
        </Section>
      );
    }
    case "steps": {
      const items = (b.items as { title: string; body: string }[]) ?? [];
      return (
        <Section key={i} tint>
          <Heading text={b.heading} />
          <ol className="grid gap-8 sm:grid-cols-2 lg:grid-cols-4">
            {items.map((it, n) => (
              <li key={it.title} className="border-t border-line pt-5">
                <span className="font-title text-5xl text-blue" aria-hidden>
                  {n + 1}
                </span>
                <h3 className="mt-4 font-display text-lg font-semibold text-ink">{it.title}</h3>
                <p className="mt-1.5 leading-relaxed text-muted">{it.body}</p>
              </li>
            ))}
          </ol>
        </Section>
      );
    }
    case "split":
      return (
        <Section key={i}>
          <div className={`grid items-center gap-12 lg:grid-cols-2 lg:gap-20 ${b.image_side === "left" ? "lg:[&>*:first-child]:order-2" : ""}`}>
            <div>
              <h2 className="text-balance font-title text-4xl leading-tight text-ink sm:text-5xl">{String(b.heading)}</h2>
              <Markdown source={String(b.body ?? "")} className="mt-2 text-lg text-muted" />
              <div className="mt-6">
                <Button cta={b.cta as Cta} primary />
              </div>
            </div>
            {b.image_id === "builtin-devices" ? (
              <ProductScene alt={ctx.media["builtin-devices"]?.alt ?? ""} />
            ) : (
              <Img id={b.image_id} media={ctx.media} sizes="(min-width: 1024px) 50vw, 100vw" className="w-full rounded-3xl" />
            )}
          </div>
        </Section>
      );
    case "stats": {
      const items = (b.items as { value: string; label: string }[]) ?? [];
      return (
        <Section key={i} tint>
          <Heading text={b.heading} />
          <dl className="grid gap-6 text-center sm:grid-cols-2 lg:grid-cols-4">
            {items.map((it) => (
              <div key={it.label}>
                <dt className="text-sm text-muted">{it.label}</dt>
                <dd className="mt-1 font-title text-5xl text-ink">{it.value}</dd>
              </div>
            ))}
          </dl>
        </Section>
      );
    }
    case "testimonials": {
      const items = (b.items as { quote: string; name: string; role?: string; hotel?: string }[]) ?? [];
      return (
        <Section key={i}>
          <Heading text={b.heading} />
          <div className="grid gap-6 md:grid-cols-2 lg:grid-cols-3">
            {items.map((t) => (
              <figure key={t.name + t.quote.slice(0, 20)} className="rounded-[var(--radius-card)] border border-line bg-surface p-6">
                <blockquote className="text-ink">“{t.quote}”</blockquote>
                <figcaption className="mt-4 text-sm text-muted">
                  <span className="font-medium text-ink">{t.name}</span>
                  {[t.role, t.hotel].filter(Boolean).length ? ` · ${[t.role, t.hotel].filter(Boolean).join(", ")}` : ""}
                </figcaption>
              </figure>
            ))}
          </div>
        </Section>
      );
    }
    case "faq": {
      const items = (b.items as { question: string; answer: string }[]) ?? [];
      return (
        <Section key={i}>
          <div className="grid gap-x-12 lg:grid-cols-[1fr_2fr]">
          <Heading text={b.heading ?? "Questions"} />
          <div className="divide-y divide-line border-y border-line">
            {items.map((q) => (
              <details key={q.question} className="group py-5">
                <summary className="flex cursor-pointer list-none items-center justify-between gap-4 font-display text-lg font-medium text-ink [&::-webkit-details-marker]:hidden">
                  {q.question}
                  <Icon name="plus" className="size-5 shrink-0 text-muted transition group-open:rotate-45" />
                </summary>
                <Markdown source={q.answer} className="mt-2 max-w-2xl text-muted" />
              </details>
            ))}
          </div>
          </div>
        </Section>
      );
    }
    case "cta":
      return (
        <section key={i} className="relative isolate overflow-hidden bg-night text-on-night">
          <DuskBackdrop />
          <div className="mx-auto max-w-6xl px-5 pb-72 pt-16 sm:px-6 md:py-28">
            <div className="max-w-lg">
              <h2 className="text-balance font-title text-4xl leading-tight sm:text-5xl">{String(b.heading)}</h2>
              {b.body ? <p className="mt-4 text-lg text-on-night/90">{String(b.body)}</p> : null}
              <div className="mt-8 flex flex-wrap gap-3">
                <Button cta={b.primary as Cta} primary night />
                <Button cta={b.secondary as Cta} night />
              </div>
            </div>
          </div>
        </section>
      );
    case "logos": {
      const items = (b.items as { image_id: string; name: string; href?: string }[]) ?? [];
      return (
        <Section key={i}>
          <Heading text={b.heading} />
          <div className="flex flex-wrap items-center justify-center gap-10 opacity-80">
            {items.map((l) => (
              <Img key={l.image_id} id={l.image_id} media={ctx.media} sizes="160px" className="h-10 w-auto" />
            ))}
          </div>
        </Section>
      );
    }
    case "pricing":
      return (
        <Section key={i}>
          <Heading text={b.heading ?? "Simple pricing"} intro={b.intro} />
          <PricingTable plans={await plans()} signupUrl={`${MERCHANT_URL}/signup`} />
        </Section>
      );
    case "rich_text":
      return (
        <Section key={i}>
          <Markdown source={String(b.body ?? "")} className="mx-auto max-w-3xl text-ink" />
        </Section>
      );
    case "lead_form":
      return (
        <Section key={i} tint>
          <div className="mx-auto max-w-3xl">
            <LeadForm
              kind={b.kind === "demo" ? "demo" : "contact"}
              heading={b.heading as string}
              intro={b.intro as string}
              locale={ctx.locale}
              countries={ctx.countries}
            />
          </div>
        </Section>
      );
    case "gallery": {
      const items = (b.items as { image_id: string; caption?: string | null; category?: string }[]) ?? [];
      const photos = items
        .map((it) => {
          const m = ctx.media[it.image_id];
          if (!m) return null;
          return {
            url: m.url,
            srcSet: m.src ? Object.entries(m.src).map(([w, u]) => `${u} ${w}w`).join(", ") : undefined,
            alt: m.alt || it.caption || "",
            width: m.width,
            height: m.height,
            caption: it.caption,
            category: it.category ?? "other",
          };
        })
        .filter((p) => p !== null);
      return (
        <Section key={i}>
          <Heading text={b.heading} intro={b.intro} />
          <GalleryGrid photos={photos} showFilters={b.show_filters !== false} />
        </Section>
      );
    }
    case "post_list":
      return (
        <Section key={i}>
          <Heading text={b.heading ?? "From the blog"} />
          <PostGrid posts={(ctx.posts ?? []).slice(0, Number(b.limit ?? 3))} />
        </Section>
      );
    default:
      return null;
  }
}

export async function Blocks({ blocks, ctx }: { blocks: Block[]; ctx: BlockContext }) {
  return <>{await Promise.all(blocks.map((b, i) => render(b, i, ctx)))}</>;
}

type Card = { path: string; title: string; excerpt?: string | null; cover?: { [key: string]: unknown } | null; published_at: string };

export function PostGrid({ posts }: { posts: { [key: string]: unknown }[] }) {
  const cards = posts as unknown as Card[];
  if (!cards.length) return <p className="text-center text-muted">No posts yet.</p>;
  return (
    <div className="grid gap-6 md:grid-cols-2 lg:grid-cols-3">
      {cards.map((p) => (
        <a key={p.path} href={p.path} className="group overflow-hidden rounded-[var(--radius-card)] border border-line bg-surface">
          {p.cover ? (
            <img src={String(p.cover.url)} alt={String(p.cover.alt ?? "")} loading="lazy" className="aspect-[16/9] w-full object-cover" />
          ) : null}
          <div className="p-5">
            <p className="text-xs text-muted">{new Date(p.published_at).toLocaleDateString(undefined, { day: "numeric", month: "long", year: "numeric" })}</p>
            <h3 className="mt-1 font-display text-lg font-semibold text-ink group-hover:text-blue">{p.title}</h3>
            {p.excerpt ? <p className="mt-2 text-sm text-muted">{p.excerpt}</p> : null}
          </div>
        </a>
      ))}
    </div>
  );
}
