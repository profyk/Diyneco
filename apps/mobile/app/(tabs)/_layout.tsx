import Ionicons from "@expo/vector-icons/Ionicons";
import { Tabs } from "expo-router";

import { orderText } from "@words/ordering/text";
import type { Schemas } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { useColours } from "@/ui";

export default function TabLayout() {
  const { customer, locale, w } = useSession();
  const c = useColours();
  const unread = useApi<Schemas["NotificationList"]>(customer ? "/customer/notifications" : null, 60_000).data?.unread ?? 0;
  const icon = (name: keyof typeof Ionicons.glyphMap) => {
    const TabIcon = ({ color, size }: { color: string; size: number }) => <Ionicons name={name} color={color} size={size} />;
    return TabIcon;
  };
  return (
    <Tabs screenOptions={{ headerShown: false, tabBarActiveTintColor: c.blue, tabBarInactiveTintColor: c.muted, tabBarStyle: { backgroundColor: c.surface, borderTopColor: c.line } }}>
      <Tabs.Screen name="index" options={{ title: w.explore, tabBarIcon: icon("search") }} />
      <Tabs.Screen name="my-stay" options={{ title: orderText(locale).my_stay, tabBarIcon: icon("bed-outline") }} />
      <Tabs.Screen name="alerts" options={{ title: w.alerts, tabBarIcon: icon("notifications-outline"), tabBarBadge: unread || undefined }} />
      <Tabs.Screen name="account" options={{ title: w.me, tabBarIcon: icon("person-outline") }} />
    </Tabs>
  );
}
