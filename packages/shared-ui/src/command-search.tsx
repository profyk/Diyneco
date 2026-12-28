"use client";

import { useEffect, useRef, useState } from "react";

import { Icon } from "./icons";
import { cn } from "./primitives";

export interface SearchHit {
  key: string;
  group: string;
  title: string;
  detail?: string;
  href: string;
}

/**
 * The search box of the top bar and its Ctrl+K (or ⌘K) dialog. The app decides what is
 * searched: it gets the typed term and passes back hits it is allowed to show.
 */
export function CommandSearch({
  label,
  placeholder,
  hint,
  hits,
  loading,
  onTerm,
  onGo,
}: {
  label: string;
  placeholder: string;
  hint: string;
  hits: SearchHit[];
  loading?: boolean;
  /** The trimmed, lower-case term; null while the dialog is closed. */
  onTerm: (term: string | null) => void;
  onGo: (href: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const [index, setIndex] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  const opener = useRef<HTMLButtonElement>(null);
  const tell = useRef(onTerm);
  tell.current = onTerm;

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setOpen(true);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  useEffect(() => {
    if (open) setTimeout(() => input.current?.focus(), 0);
    else setQ("");
  }, [open]);
  useEffect(() => tell.current(open ? q.trim().toLowerCase() : null), [open, q]);

  const close = () => {
    setOpen(false);
    opener.current?.focus();
  };
  const go = (h: SearchHit | undefined) => {
    if (!h) return;
    setOpen(false);
    onGo(h.href);
  };

  return (
    <>
      <button
        ref={opener}
        type="button"
        onClick={() => setOpen(true)}
        aria-label={label}
        className="flex h-10 items-center gap-2.5 rounded-xl text-left text-sm text-muted transition hover:text-ink max-sm:w-10 max-sm:justify-center sm:w-full sm:max-w-sm sm:border sm:border-line sm:bg-surface-2 sm:px-3.5 sm:hover:border-blue/40"
      >
        <Icon name="search" className="size-4 shrink-0" />
        <span className="truncate max-sm:hidden">{label}</span>
        <kbd className="ml-auto hidden rounded-md border border-line bg-surface px-1.5 py-0.5 font-sans text-[11px] text-muted md:inline">Ctrl K</kbd>
      </button>
      {open ? (
        <div className="fixed inset-0 z-50 flex items-start justify-center bg-[#020817]/50 p-4 pt-[12vh] backdrop-blur-sm" onClick={close}>
          <div
            role="dialog"
            aria-modal="true"
            aria-label="Search"
            className="w-full max-w-xl overflow-hidden rounded-2xl border border-line bg-surface shadow-float"
            onClick={(e) => e.stopPropagation()}
          >
            <input
              ref={input}
              type="search"
              aria-label="Search"
              placeholder={placeholder}
              className="w-full border-b border-line bg-transparent px-5 py-4 text-base text-ink outline-none"
              value={q}
              onChange={(e) => {
                setQ(e.target.value);
                setIndex(0);
              }}
              onKeyDown={(e) => {
                if (e.key === "ArrowDown") {
                  e.preventDefault();
                  setIndex((i) => Math.min(i + 1, hits.length - 1));
                } else if (e.key === "ArrowUp") {
                  e.preventDefault();
                  setIndex((i) => Math.max(i - 1, 0));
                } else if (e.key === "Enter") go(hits[index]);
                else if (e.key === "Escape") close();
                else if (e.key === "Tab") e.preventDefault(); // arrows move through the results
              }}
            />
            <ul className="max-h-[50vh] overflow-auto p-1.5" role="listbox" aria-label="Results">
              {!hits.length ? (
                <li className="px-3.5 py-3 text-sm text-muted">{!q.trim() ? hint : loading ? "Searching…" : "Nothing found."}</li>
              ) : (
                hits.map((h, i) => (
                  <li key={h.key} role="option" aria-selected={i === index}>
                    <button
                      type="button"
                      tabIndex={-1}
                      onMouseEnter={() => setIndex(i)}
                      onClick={() => go(h)}
                      className={cn("flex w-full items-baseline gap-3 rounded-lg px-3.5 py-2.5 text-left", i === index && "bg-tint")}
                    >
                      <span className="w-20 shrink-0 text-xs text-muted">{h.group}</span>
                      <span className="truncate font-medium text-ink">{h.title}</span>
                      {h.detail ? <span className="ml-auto truncate text-xs text-muted">{h.detail}</span> : null}
                    </button>
                  </li>
                ))
              )}
            </ul>
          </div>
        </div>
      ) : null}
    </>
  );
}
