import type { Metadata } from "next";

import { TableOrder } from "@/dining/TableOrder";

export const metadata: Metadata = { title: "Order at your table", robots: { index: false, follow: false } };

export default function Page() {
  return <TableOrder />;
}
