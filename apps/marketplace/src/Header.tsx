"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";

import { MERCHANT_URL } from "./config";
import { LOCALE_COOKIE, LOCALE_NAMES, LOCALES, type Locale } from "./i18n";
import { useSession } from "./Session";

export function Header() {
  const { customer, ready, t, locale } = useSession();
  const router = useRouter();
  const choose = (l: Locale) => {
    document.cookie = `${LOCALE_COOKIE}=${l}; path=/; max-age=31536000; samesite=lax`;
    router.refresh();
  };
  return (
    <header className="sticky top-0 z-30 border-b border-white/10 bg-brand text-white">
      <div className="mx-auto flex max-w-6xl items-center gap-4 px-4 py-3 sm:px-6">
        <Link href="/" className="flex items-center gap-2 font-display text-lg font-semibold" aria-label="Diyneco home">
          <img src="/brand/diyneco-icon.png" alt="" width={36} height={36} className="h-9 w-9 rounded-lg" />
          Diyneco
        </Link>
        <nav className="ml-auto flex items-center gap-3 text-sm">
          <a href={`${MERCHANT_URL}/signup`} className="hidden rounded-full px-3 py-1.5 hover:bg-white/10 md:inline">
            {t.list_property}
          </a>
          <label className="sr-only" htmlFor="lang">
            {t.language}
          </label>
          <select
            id="lang"
            value={locale}
            onChange={(e) => choose(e.target.value as Locale)}
            className="rounded-full border border-white/20 bg-transparent px-2 py-1 text-white [&>option]:text-ink"
          >
            {LOCALES.map((l) => (
              <option key={l} value={l}>
                {LOCALE_NAMES[l]}
              </option>
            ))}
          </select>
          {!ready ? null : customer ? (
            <Link href="/account" className="rounded-full bg-white px-3 py-1.5 font-medium text-brand">
              {customer.name.split(" ")[0]}
            </Link>
          ) : (
            <Link href="/account/sign-in" className="rounded-full bg-white px-3 py-1.5 font-medium text-brand">
              {t.sign_in}
            </Link>
          )}
        </nav>
      </div>
    </header>
  );
}
