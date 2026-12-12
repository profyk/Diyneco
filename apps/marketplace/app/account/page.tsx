import type { Metadata } from "next";

import { AccountHome } from "@/Account";

export const metadata: Metadata = { title: "My account", robots: { index: false, follow: false } };

export default function Page() {
  return <AccountHome />;
}
