import { DarkTheme, DefaultTheme, Stack, ThemeProvider, useRouter } from "expo-router";
import * as Notifications from "expo-notifications";
import * as SplashScreen from "expo-splash-screen";
import { StatusBar } from "expo-status-bar";
import { useEffect, useRef } from "react";
import { useColorScheme } from "react-native";

import { SITE_URL } from "@/lib/config";
import { readLink } from "@/lib/links";
import { SessionProvider, useSession } from "@/lib/session";
import { useColours } from "@/ui";

void SplashScreen.preventAutoHideAsync();

function Screens() {
  const { ready, customer, t, w } = useSession();
  const c = useColours();
  const router = useRouter();
  const tapped = Notifications.useLastNotificationResponse();
  const handled = useRef<string | null>(null);
  useEffect(() => {
    if (ready) SplashScreen.hide();
  }, [ready]);
  // A tap on a notification opens the screen it is about; only the app's own screens.
  useEffect(() => {
    const id = tapped?.notification.request.identifier;
    const link = tapped?.notification.request.content.data?.link;
    if (!ready || !id || handled.current === id) return;
    handled.current = id;
    const target = typeof link === "string" ? readLink(link, SITE_URL) : null;
    router.push((target?.screen === "path" ? target.path : "/alerts") as "/alerts");
  }, [ready, tapped, router]);
  // The form every new traveller fills in once, whichever way they signed up.
  useEffect(() => {
    if (ready && customer && !customer.profile_complete) router.push("/profile");
  }, [ready, customer, router]);
  if (!ready) return null;
  return (
    <Stack screenOptions={{ headerStyle: { backgroundColor: c.surface }, headerTintColor: c.ink, contentStyle: { backgroundColor: c.bg }, headerBackButtonDisplayMode: "minimal" }}>
      <Stack.Screen name="(tabs)" options={{ headerShown: false, title: "Diyneco" }} />
      <Stack.Screen name="auth/index" options={{ title: "Diyneco", presentation: "modal" }} />
      <Stack.Screen name="auth/callback" options={{ headerShown: false }} />
      <Stack.Screen name="profile" options={{ title: t.account }} />
      <Stack.Screen name="property/[slug]" options={{ title: "" }} />
      <Stack.Screen name="menu/[slug]" options={{ title: "" }} />
      <Stack.Screen name="book" options={{ title: t.review_booking }} />
      <Stack.Screen name="reserve" options={{ title: t.reserve_table }} />
      <Stack.Screen name="table" options={{ title: t.table }} />
      <Stack.Screen name="scan" options={{ title: w.scan, presentation: "modal" }} />
      <Stack.Screen name="pay" options={{ title: "", gestureEnabled: false }} />
      <Stack.Screen name="help" options={{ title: w.support }} />
    </Stack>
  );
}

export default function Layout() {
  const dark = useColorScheme() === "dark";
  return (
    <ThemeProvider value={dark ? DarkTheme : DefaultTheme}>
      <SessionProvider>
        <Screens />
        <StatusBar style="auto" />
      </SessionProvider>
    </ThemeProvider>
  );
}
