import { cn, Icon, type IconName } from "@diyneco/shared-ui";

/**
 * The picture of the home page: one order on the guest's tablet, on the kitchen display and on
 * the room's bill. Drawn with the product's own colours and type, so it stays sharp and follows
 * the theme. It is an example, not a customer's data, and says so.
 */
export function ProductScene({ alt, className }: { alt: string; className?: string }) {
  return (
    <figure className={className}>
      <div role="img" aria-label={alt} className="relative mx-auto max-w-xl select-none pb-32">
        <div className="rounded-[28px] border border-on-night/15 bg-surface p-5 shadow-float sm:mr-16">
          <div className="flex items-center justify-between text-sm">
            <span className="font-display font-semibold text-ink">Room 204</span>
            <span className="text-muted">Dinner menu</span>
          </div>
          <ul className="mt-4 grid gap-2.5">
            {[
              ["Grilled line fish", "Lemon butter, seasonal greens", true],
              ["Garden burger", "Halloumi, tomato, basil", false],
              ["Malva pudding", "Warm custard", false],
            ].map(([name, text, on]) => (
              <li key={String(name)} className={cn("flex items-center gap-3 rounded-2xl border p-3", on ? "border-blue bg-tint" : "border-line")}>
                <span className={cn("flex size-10 items-center justify-center rounded-xl", on ? "bg-blue text-on-night" : "bg-surface-2 text-muted")}>
                  <Icon name={on ? "check" : "utensils"} className="size-5" />
                </span>
                <span className="min-w-0">
                  <span className="block truncate text-sm font-semibold text-ink">{name}</span>
                  <span className="block truncate text-xs text-muted">{text}</span>
                </span>
              </li>
            ))}
          </ul>
          <div className="mt-4 rounded-xl bg-brand py-3 text-center text-sm font-semibold text-on-brand">Place order</div>
        </div>
        <Slip className="absolute bottom-0 left-0 w-[47%]" icon="clipboard" title="Kitchen" lines={["1 × Grilled line fish", "Room 204"]} state="Being prepared" tone="bg-warn-bg text-warn" />
        <Slip className="absolute -bottom-6 right-0 w-[47%]" icon="receipt" title="Room bill" lines={["Grilled line fish", "Added to room 204"]} state="On the bill" tone="bg-good-bg text-good" />
      </div>
      <figcaption className="mt-10 text-center text-xs text-on-night/60">Example order</figcaption>
    </figure>
  );
}

function Slip({ className, icon, title, lines, state, tone }: { className: string; icon: IconName; title: string; lines: string[]; state: string; tone: string }) {
  return (
    <div className={cn("rounded-2xl border border-line bg-surface p-4 shadow-float", className)}>
      <p className="flex items-center gap-2 text-xs font-semibold text-muted">
        <Icon name={icon} className="size-4" />
        {title}
      </p>
      <p className="mt-2 truncate text-sm font-semibold text-ink">{lines[0]}</p>
      <p className="truncate text-xs text-muted">{lines[1]}</p>
      <p className={cn("mt-3 inline-block rounded-full px-2.5 py-1 text-xs font-medium", tone)}>{state}</p>
    </div>
  );
}
