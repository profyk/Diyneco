import type { Metadata, Viewport } from "next";

import { THEME_SCRIPT } from "@diyneco/shared-ui/theme-script";

import "@diyneco/shared-ui/fonts.css";
import "./globals.css";


export const metadata: Metadata = {
  title: "Diyneco",
  manifest: "/manifest.webmanifest",
  appleWebApp: { capable: true, title: "Room", statusBarStyle: "black-translucent" },
  robots: { index: false, follow: false },
};

export const viewport: Viewport = {
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#0b2350" },
    { media: "(prefers-color-scheme: dark)", color: "#050d1c" },
  ],
  width: "device-width",
  initialScale: 1,
  maximumScale: 1,
  userScalable: false,
  viewportFit: "cover",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: THEME_SCRIPT }} />
      </head>
      <body>{children}</body>
    </html>
  );
}
