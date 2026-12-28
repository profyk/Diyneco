import type { ReactNode } from "react";

import { DuskScene } from "./dusk";
import { cn } from "./primitives";

/** The Diyneco mark and name, for dark pictures. */
export function BrandMark({ className }: { className?: string }) {
  return (
    <span role="img" aria-label="Diyneco" className={cn("inline-flex items-center gap-3", className)}>
      <img src="/brand/diyneco-icon.png" alt="" width={44} height={44} className="size-11 rounded-xl ring-1 ring-gold/50" />
      <span className="font-title text-2xl text-on-night">Diyneco</span>
    </span>
  );
}

/**
 * Every signed-out screen (sign-in, two-step codes, invitations, device setup): the hotel at
 * dusk beside a quiet form. On a phone the picture is a band above the form.
 */
export function EntryScreen({
  title,
  subtitle,
  portal,
  about,
  size = "sm",
  children,
}: {
  title: string;
  subtitle?: ReactNode;
  /** Which app this is, on the picture. */
  portal: string;
  about?: string;
  /** Form width: sm for a sign-in, md for device codes, lg for the registration steps. */
  size?: "sm" | "md" | "lg";
  children: ReactNode;
}) {
  return (
    <main className="grid min-h-dvh grid-rows-[auto_1fr] bg-surface lg:grid-cols-[1.12fr_1fr] lg:grid-rows-1">
      <div className="relative isolate h-48 overflow-hidden bg-night text-on-night sm:h-60 lg:sticky lg:top-0 lg:h-dvh">
        <DuskScene className="absolute inset-0 -z-20 h-full w-full" />
        <div className="absolute inset-0 -z-10 bg-gradient-to-b from-night/70 to-transparent to-50%" />
        <BrandMark className="absolute left-5 top-5 sm:left-8 sm:top-8 lg:left-12 lg:top-12" />
        <div className="absolute inset-x-12 top-36 hidden max-w-md lg:block">
          <p className="text-balance font-title text-4xl leading-tight xl:text-5xl">{portal}</p>
          {about ? <p className="mt-4 max-w-sm text-lg leading-relaxed text-on-night/85">{about}</p> : null}
        </div>
      </div>
      <div className={cn("flex justify-center px-5 py-10 sm:px-8 lg:py-12", size !== "lg" && "lg:items-center")}>
        <div className={cn("w-full", { sm: "max-w-sm", md: "max-w-md", lg: "max-w-xl" }[size])}>
          <h1 className="text-balance font-title text-4xl leading-tight text-ink">{title}</h1>
          {subtitle ? <p className="mt-2 text-muted">{subtitle}</p> : null}
          <div
            className={cn(
              "mt-8",
              // Roomier fields than inside the apps; code fields keep their own size.
              "[&_input:not([type=checkbox]):not([type=radio]):not([class*=font-mono])]:h-12 [&_button[type=submit]]:min-h-12 [&_button[type=submit]]:text-base",
            )}
          >
            {children}
          </div>
        </div>
      </div>
    </main>
  );
}
