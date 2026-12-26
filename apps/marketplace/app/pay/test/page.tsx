import type { Metadata } from "next";
import { Suspense } from "react";

import { PayTest } from "@/pay/PayReturn";

export const metadata: Metadata = { title: "Payment", robots: { index: false, follow: false } };

export default function Page() {
  return (
    <Suspense>
      <PayTest />
    </Suspense>
  );
}
