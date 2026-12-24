import { orderText } from "@words/ordering/text";
import { Stack, useLocalSearchParams } from "expo-router";

import { MenuView } from "@/features/menu";
import type { Schemas } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { Loading, Screen, T } from "@/ui";

/** The menu for reading. Ordering starts from a table's QR code or a stay. */
export default function PropertyMenu() {
  const t = orderText(useSession().locale);
  const { slug } = useLocalSearchParams<{ slug: string }>();
  const { data, problem, reload } = useApi<Schemas["GuestMenu"]>(`/marketplace/properties/${encodeURIComponent(slug)}/menu`);
  return (
    <Screen onRefresh={reload}>
      <Stack.Screen options={{ title: t.menu }} />
      <T kind="muted">{t.table_help}</T>
      {data ? <MenuView menu={data} /> : <Loading problem={problem} retry={reload} />}
    </Screen>
  );
}
