import type { Metadata } from "next";
import { Suspense } from "react";

import { SignUp } from "@/Account";

export const metadata: Metadata = { robots: { index: false, follow: false } };

export default function Page() {
  return (
    <Suspense>
      <SignUp />
    </Suspense>
  );
}
