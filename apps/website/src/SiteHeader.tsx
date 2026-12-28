"use client";

import { cn, Icon } from "@diyneco/shared-ui";
import { usePathname } from "next/navigation";
import { useState } from "react";

export function SiteHeader({
  siteName,
  links,
  merchantUrl,
}: {
  siteName: string;
  links: { label: string; href: string }[];
  merchantUrl: string;
}) {
  const [open, setOpen] = useState(false);
  const path = usePathname();
  return (
    <header className="sticky top-0 z-30 bg-night text-on-night">
      <div className="mx-auto flex h-16 max-w-6xl items-center justify-between gap-4 px-4 sm:px-6">
        <a href="/" className="flex items-center gap-2" aria-label={`${siteName} home`}>
          <img src="/brand/diyneco-icon.png" alt="" width={40} height={40} className="h-10 w-10 rounded-lg ring-1 ring-gold/50" />
          <span className="font-title text-2xl text-on-night">{siteName}</span>
        </a>
        <nav className="hidden items-center gap-6 md:flex" aria-label="Main">
          {links.map((l) => (
            <a
              key={l.href}
              href={l.href}
              aria-current={path === l.href ? "page" : undefined}
              className={cn("text-sm font-medium", path === l.href ? "text-gold" : "text-on-night/85 hover:text-on-night")}
            >
              {l.label}
            </a>
          ))}
        </nav>
        <div className="hidden items-center gap-3 md:flex">
          <a href={`${merchantUrl}/`} className="text-sm font-medium text-on-night/85 hover:text-on-night">
            Sign in
          </a>
          <a href={`${merchantUrl}/signup`} className="inline-flex h-10 items-center rounded-full bg-gold px-5 text-sm font-medium text-night-ink hover:opacity-90">
            Start free trial
          </a>
        </div>
        <button type="button" className="flex size-11 items-center justify-center rounded-full text-on-night hover:bg-on-night/10 md:hidden" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
          <Icon name={open ? "close" : "menu"} /><span className="sr-only">Menu</span>
        </button>
      </div>
      {open ? (
        <nav className="flex flex-col gap-1 border-t border-on-night/15 px-4 py-3 md:hidden" aria-label="Main">
          {links.map((l) => (
            <a key={l.href} href={l.href} className="rounded-lg px-3 py-3 text-on-night hover:bg-on-night/10">
              {l.label}
            </a>
          ))}
          <a href={`${merchantUrl}/`} className="rounded-lg px-3 py-3 text-on-night hover:bg-on-night/10">
            Sign in
          </a>
          <a href={`${merchantUrl}/signup`} className="mt-1 rounded-[10px] bg-gold px-3 py-3 text-center font-medium text-night-ink">
            Start free trial
          </a>
        </nav>
      ) : null}
    </header>
  );
}
