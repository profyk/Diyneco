"use client";

import { type ComponentType, type ReactNode, useEffect, useRef, useState } from "react";

import { Icon, type IconName } from "./icons";
import { cn } from "./primitives";
import { ThemeSwitch } from "./theme";

// The frame of the Merchant app and the Admin panel: a quiet sidebar whose sections fold, a top
// bar that says where you are, and the page. Sidebar and page scroll separately. On small
// screens the sidebar becomes a drawer; on large ones it narrows to icons. Both are remembered.

export interface NavItem {
  href: string;
  label: string;
  icon: IconName;
  /** A small count or marker after the label (for example waiting requests). */
  badge?: ReactNode;
}

export interface NavGroup {
  title?: string;
  items: NavItem[];
}

type LinkLike = ComponentType<{
  href: string;
  className?: string;
  onClick?: () => void;
  title?: string;
  "aria-current"?: "page";
  children: ReactNode;
}>;

const COLLAPSE_KEY = "diyneco.nav.collapsed";
const FOLDED_KEY = "diyneco.nav.folded";

function isActive(href: string, pathname: string): boolean {
  return href === "/" ? pathname === "/" : pathname === href || pathname.startsWith(`${href}/`);
}

function initials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  return ((parts[0]?.[0] ?? "") + (parts.length > 1 ? (parts[parts.length - 1]?.[0] ?? "") : "")).toUpperCase() || "?";
}

export function AppShell({
  product,
  context,
  groups,
  pathname,
  link: Link,
  user,
  userLinks,
  onSignOut,
  topbar,
  status,
  banner,
  children,
}: {
  /** Shown after the logo, e.g. "Admin". */
  product?: string;
  /** Under the logo: the hotel, a hotel switcher or a short line. */
  context?: ReactNode;
  groups: NavGroup[];
  pathname: string;
  link: LinkLike;
  user: { name: string; detail?: string };
  /** Extra links in the user menu, e.g. My account. */
  userLinks?: { href: string; label: string }[];
  onSignOut: () => void;
  /** Middle of the top bar, e.g. search. */
  topbar?: ReactNode;
  /** Right side of the top bar before the theme switch, e.g. the live badge. */
  status?: ReactNode;
  /** A full-width notice under the top bar. */
  banner?: ReactNode;
  children: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const [collapsed, setCollapsed] = useState(false);
  const [folded, setFolded] = useState<string[]>([]);
  const main = useRef<HTMLElement>(null);

  useEffect(() => {
    try {
      setCollapsed(localStorage.getItem(COLLAPSE_KEY) === "1");
      setFolded((localStorage.getItem(FOLDED_KEY) ?? "").split("|").filter(Boolean));
    } catch {
      /* not remembered */
    }
  }, []);

  // The page scrolls inside <main>, so a new page starts at its top and the drawer closes.
  useEffect(() => {
    main.current?.scrollTo({ top: 0 });
    setOpen(false);
  }, [pathname]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open]);

  const toggleCollapsed = () => {
    const next = !collapsed;
    setCollapsed(next);
    try {
      localStorage.setItem(COLLAPSE_KEY, next ? "1" : "0");
    } catch {
      /* not remembered */
    }
  };

  const toggleFolded = (title: string) => {
    const next = folded.includes(title) ? folded.filter((t) => t !== title) : [...folded, title];
    setFolded(next);
    try {
      localStorage.setItem(FOLDED_KEY, next.join("|"));
    } catch {
      /* not remembered */
    }
  };

  const narrow = collapsed && !open;
  // Where the person is, for the top bar.
  const here = groups
    .flatMap((g) => g.items.map((item) => ({ group: g.title, item })))
    .filter((x) => isActive(x.item.href, pathname))
    .sort((a, b) => b.item.href.length - a.item.href.length)[0];

  return (
    <div className="flex h-dvh overflow-hidden bg-bg">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-50 focus:rounded-md focus:bg-surface focus:px-3 focus:py-2">
        Skip to content
      </a>
      <aside
        aria-label="Sidebar"
        className={cn(
          "fixed inset-y-0 left-0 z-40 flex h-dvh shrink-0 flex-col border-r border-line bg-surface text-ink shadow-float transition-[transform,width] duration-200 lg:static lg:translate-x-0 lg:shadow-none",
          open ? "translate-x-0" : "-translate-x-full max-lg:invisible",
          narrow ? "w-[76px]" : "w-[272px]",
        )}
      >
        <div className={cn("flex h-16 shrink-0 items-center gap-2.5 px-5", narrow && "justify-center px-0")}>
          <img src="/brand/diyneco-icon.png" alt="" className="size-8 shrink-0 object-contain" />
          {narrow ? null : (
            <span className="flex min-w-0 items-center gap-2 font-display text-lg font-semibold tracking-tight text-ink">
              Diyneco
              {product ? <span className="rounded-md bg-tint px-1.5 py-0.5 font-sans text-[11px] font-semibold tracking-normal text-blue">{product}</span> : null}
            </span>
          )}
          <button
            type="button"
            onClick={() => setOpen(false)}
            aria-label="Close menu"
            className="ml-auto flex size-10 items-center justify-center rounded-lg text-muted hover:bg-surface-2 hover:text-ink lg:hidden"
          >
            <Icon name="close" />
          </button>
        </div>
        {context && !narrow ? <div className="shrink-0 px-4 pb-3 pt-1">{context}</div> : null}
        <nav aria-label="Main" className="dy-scroll min-h-0 flex-1 overflow-y-auto overscroll-contain px-3 pb-4">
          {groups.map((g, gi) => {
            if (!g.items.length) return null;
            // The section of the open page never hides it.
            const shut = !narrow && !!g.title && folded.includes(g.title) && here?.group !== g.title;
            return (
              <div key={g.title ?? gi} className="mt-2 first:mt-0">
                {g.title && !narrow ? (
                  <button
                    type="button"
                    aria-expanded={!shut}
                    onClick={() => toggleFolded(g.title ?? "")}
                    className="group/h flex w-full items-center justify-between rounded-lg px-3 pb-1.5 pt-2.5 text-xs font-semibold text-muted hover:text-ink"
                  >
                    {g.title}
                    <Icon name="chevronRight" className={cn("size-3.5 transition", shut ? "" : "rotate-90 opacity-0 group-hover/h:opacity-100 group-focus-visible/h:opacity-100")} />
                  </button>
                ) : g.title ? (
                  <div className="mx-3 my-2 border-t border-line" aria-hidden />
                ) : null}
                {shut ? null : (
                  <ul className="flex flex-col gap-0.5">
                    {g.items.map((n) => {
                      const active = here?.item.href === n.href;
                      return (
                        <li key={n.href}>
                          <Link
                            href={n.href}
                            onClick={() => setOpen(false)}
                            aria-current={active ? "page" : undefined}
                            title={narrow ? n.label : undefined}
                            className={cn(
                              "group flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm transition lg:py-2",
                              narrow && "justify-center px-0",
                              active ? "bg-tint font-semibold text-blue" : "font-medium text-ink/80 hover:bg-surface-2 hover:text-ink",
                            )}
                          >
                            <Icon name={n.icon} className={cn("size-[18px] shrink-0", active ? "" : "text-muted group-hover:text-ink")} />
                            {narrow ? <span className="sr-only">{n.label}</span> : <span className="min-w-0 flex-1 truncate">{n.label}</span>}
                            {n.badge && !narrow ? <span className="shrink-0">{n.badge}</span> : null}
                          </Link>
                        </li>
                      );
                    })}
                  </ul>
                )}
              </div>
            );
          })}
        </nav>
        <div className="shrink-0 border-t border-line p-3">
          <div className={cn("flex items-center gap-3 px-2 py-1.5", narrow && "justify-center px-0")}>
            <span
              className="flex size-9 shrink-0 items-center justify-center rounded-full bg-brand text-xs font-semibold text-on-brand"
              title={narrow ? user.name : undefined}
            >
              {initials(user.name)}
            </span>
            {narrow ? null : (
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-semibold text-ink">{user.name}</p>
                {user.detail ? <p className="truncate text-xs text-muted">{user.detail}</p> : null}
              </div>
            )}
          </div>
          <div className={cn("mt-1 flex items-center gap-1", narrow && "flex-col")}>
            {narrow
              ? null
              : userLinks?.map((l) => (
                  <Link key={l.href} href={l.href} onClick={() => setOpen(false)} className="rounded-lg px-2.5 py-2 text-xs font-medium text-muted hover:bg-surface-2 hover:text-ink">
                    {l.label}
                  </Link>
                ))}
            <button
              type="button"
              onClick={onSignOut}
              title="Sign out"
              className="flex items-center gap-1.5 rounded-lg px-2.5 py-2 text-xs font-medium text-muted hover:bg-surface-2 hover:text-ink"
            >
              <Icon name="logout" className="size-4" />
              {narrow ? <span className="sr-only">Sign out</span> : "Sign out"}
            </button>
            <button
              type="button"
              onClick={toggleCollapsed}
              aria-label={collapsed ? "Widen the menu" : "Narrow the menu"}
              title={collapsed ? "Widen the menu" : "Narrow the menu"}
              className={cn("hidden size-8 items-center justify-center rounded-lg text-muted hover:bg-surface-2 hover:text-ink lg:flex", !narrow && "ml-auto")}
            >
              <Icon name={collapsed ? "chevronRight" : "chevronLeft"} className="size-4" />
            </button>
          </div>
        </div>
      </aside>
      {open ? <button type="button" aria-label="Close menu" className="fixed inset-0 z-30 bg-[#020817]/60 backdrop-blur-[2px] lg:hidden" onClick={() => setOpen(false)} /> : null}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="z-20 flex h-16 shrink-0 items-center gap-3 border-b border-line bg-surface/85 px-4 backdrop-blur-md lg:px-8">
          <button
            type="button"
            onClick={() => setOpen(true)}
            aria-label="Open menu"
            className="flex size-10 items-center justify-center rounded-xl text-ink hover:bg-surface-2 lg:hidden"
          >
            <Icon name="menu" />
          </button>
          {here ? (
            <p className="min-w-0 shrink-0 truncate text-sm max-md:flex-1 md:max-w-64">
              {here.group ? <span className="text-muted max-md:hidden">{here.group} / </span> : null}
              <span className="font-semibold text-ink">{here.item.label}</span>
            </p>
          ) : (
            <span className="flex-1 md:hidden" />
          )}
          <div className="flex min-w-0 justify-end md:flex-1 md:justify-center">{topbar}</div>
          <div className="flex shrink-0 items-center gap-2">
            {status}
            <span className="hidden sm:block">
              <ThemeSwitch />
            </span>
          </div>
        </header>
        {banner}
        <main id="main" ref={main} tabIndex={-1} className="dy-scroll min-h-0 flex-1 overflow-y-auto overscroll-contain focus:outline-none">
          <div className="mx-auto w-full max-w-[1400px] px-4 py-6 sm:py-8 lg:px-8">{children}</div>
          <div className="flex items-center justify-between gap-3 border-t border-line px-4 py-4 text-sm text-muted sm:hidden">
            Theme
            <ThemeSwitch />
          </div>
        </main>
      </div>
    </div>
  );
}
