import type { Metadata, Viewport } from "next";
import Link from "next/link";

import { MERCHANT_URL, SITE_URL } from "@/config";
import { Header } from "@/Header";
import { FeedbackWidget } from "@/Help";
import { dict } from "@/i18n";
import { currentLocale } from "@/locale";
import { SessionProvider } from "@/Session";
import { ThemeSwitch } from "@diyneco/shared-ui";

import { THEME_SCRIPT } from "@diyneco/shared-ui/theme-script";

import "@diyneco/shared-ui/fonts.css";
import "./globals.css";

export const metadata: Metadata = {
  metadataBase: new URL(SITE_URL),
  title: { default: "Diyneco: verified hotels, lodges and guest houses", template: "%s | Diyneco" },
  description: "Find and book verified hotels, guest houses, lodges, safari camps and self-catering stays across Africa, at the real price for your dates.",
  openGraph: { siteName: "Diyneco", type: "website", images: ["/brand/diyneco-logo.png"] },
};

export const viewport: Viewport = { themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#0b2350" },
    { media: "(prefers-color-scheme: dark)", color: "#050d1c" },
  ], width: "device-width", initialScale: 1 };

const WEBSITE = (process.env.NEXT_PUBLIC_WEBSITE_URL ?? "https://www.diyneco.com").replace(/\/$/, "");

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  const locale = await currentLocale();
  const t = dict(locale);
  return (
    <html lang={locale} suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: THEME_SCRIPT }} />
      </head>
      <body className="flex min-h-dvh flex-col">
        <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:z-50 focus:rounded focus:bg-surface focus:px-3 focus:py-2">
          Skip to content
        </a>
        <SessionProvider locale={locale} t={t}>
          <Header />
          <main id="main" className="flex-1">
            {children}
          </main>
          <div className="border-t border-line bg-surface-2">
            <div className="mx-auto max-w-6xl px-4 py-6 sm:px-6">
              <FeedbackWidget />
            </div>
          </div>
        </SessionProvider>
        <footer className="border-t border-line bg-surface">
          <div className="mx-auto grid max-w-6xl gap-8 px-4 py-10 text-sm sm:px-6 md:grid-cols-4">
            <div>
              <p className="font-display text-lg font-semibold text-brand">Diyneco</p>
              <p className="mt-1 text-muted">{t.tagline}</p>
            </div>
            <div>
              <p className="font-semibold">{t.destinations}</p>
              <ul className="mt-2 grid gap-1 text-muted">
                <li><Link href="/search" className="hover:text-blue">{t.search}</Link></li>
                <li><Link href="/destinations/ZA" className="hover:text-blue">South Africa</Link></li>
              </ul>
            </div>
            <div>
              <p className="font-semibold">Diyneco</p>
              <ul className="mt-2 grid gap-1 text-muted">
                <li><a href={`${MERCHANT_URL}/signup`} className="hover:text-blue">{t.list_property}</a></li>
                <li><a href={`${WEBSITE}/contact`} className="hover:text-blue">{t.contact}</a></li>
              </ul>
            </div>
            <div>
              <p className="font-semibold">{t.legal}</p>
              <ul className="mt-2 grid gap-1 text-muted">
                <li><a href={`${WEBSITE}/legal/terms`} className="hover:text-blue">{t.terms}</a></li>
                <li><a href={`${WEBSITE}/legal/privacy`} className="hover:text-blue">{t.privacy}</a></li>
              </ul>
            </div>
          </div>
          <div className="flex flex-wrap items-center justify-center gap-4 border-t border-line py-4 text-xs text-muted">
            <p>© {new Date().getFullYear()} Diyneco. {t.verified}.</p>
            <ThemeSwitch />
          </div>
        </footer>
      </body>
    </html>
  );
}
