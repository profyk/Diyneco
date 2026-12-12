import type { Metadata } from "next";
import { Suspense } from "react";

import { Verify } from "@/Account";

export const metadata: Metadata = { robots: { index: false, follow: false } };

export default function Page() {
  return (
    <Suspense>
      <Verify />
    </Suspense>
  );
}
