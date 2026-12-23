import type { Metadata } from "next";

import { MyStay } from "@/mystay/MyStay";

export const metadata: Metadata = { title: "My stay", robots: { index: false, follow: false } };

export default function Page() {
  return <MyStay />;
}
