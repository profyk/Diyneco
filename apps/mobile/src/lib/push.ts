/** Push notifications (D123). Asked for only when the traveller taps the button that explains
 * them, and tied to this sign-in: signing out ends them. */
import * as Device from "expo-device";
import * as Notifications from "expo-notifications";
import { Platform } from "react-native";

import { call } from "./api";
import { PROJECT_ID } from "./config";

Notifications.setNotificationHandler({
  handleNotification: async () => ({ shouldShowBanner: true, shouldShowList: true, shouldPlaySound: false, shouldSetBadge: false }),
});

export type PushState = "on" | "ask" | "denied" | "unavailable";
let token: string | null = null;

async function register(): Promise<void> {
  if (Platform.OS === "android") {
    await Notifications.setNotificationChannelAsync("updates", { name: "Orders and bookings", importance: Notifications.AndroidImportance.HIGH });
  }
  token = (await Notifications.getExpoPushTokenAsync({ projectId: PROJECT_ID })).data;
  await call("PUT", "/customer/push-devices", { token, platform: Platform.OS === "ios" ? "ios" : "android" });
}

/** On every sign-in and start: tells the API about this phone if the traveller already agreed. */
export async function syncPush(ask = false): Promise<PushState> {
  if (!PROJECT_ID || !Device.isDevice) return "unavailable";
  let p = await Notifications.getPermissionsAsync();
  if (!p.granted && ask && p.canAskAgain) p = await Notifications.requestPermissionsAsync();
  if (!p.granted) return p.canAskAgain ? "ask" : "denied";
  await register();
  return "on";
}

export async function forgetPush(): Promise<void> {
  if (token) await call("POST", "/customer/push-devices/remove", { token }).catch(() => undefined);
  token = null;
  await Notifications.setBadgeCountAsync(0).catch(() => undefined);
}
