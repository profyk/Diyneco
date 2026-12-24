import type { ExpoConfig } from "expo/config";

const site = new URL(process.env.EXPO_PUBLIC_SITE_URL ?? "https://diyneco-marketplace.vercel.app").host;
const projectId = process.env.EAS_PROJECT_ID;

const config: ExpoConfig = {
  name: "Diyneco",
  slug: "diyneco",
  scheme: "diyneco",
  version: "1.0.0",
  orientation: "portrait",
  icon: "./assets/icon.png",
  userInterfaceStyle: "automatic",
  ios: {
    bundleIdentifier: "com.diyneco.app",
    supportsTablet: true,
    usesAppleSignIn: true,
    associatedDomains: [`applinks:${site}`],
    infoPlist: { ITSAppUsesNonExemptEncryption: false },
  },
  android: {
    package: "com.diyneco.app",
    adaptiveIcon: { foregroundImage: "./assets/icon.png", backgroundColor: "#0b2350" },
    // The camera only reads QR codes: it never records sound.
    blockedPermissions: ["android.permission.RECORD_AUDIO"],
    intentFilters: [
      {
        action: "VIEW",
        autoVerify: true,
        data: ["/my-stay", "/table", "/account"].map((pathPrefix) => ({ scheme: "https", host: site, pathPrefix })),
        category: ["BROWSABLE", "DEFAULT"],
      },
    ],
  },
  plugins: [
    "expo-router",
    "expo-secure-store",
    "expo-web-browser",
    "expo-apple-authentication",
    ["expo-camera", { cameraPermission: "Diyneco uses the camera to scan the QR code on your table or room tablet.", recordAudioAndroid: false }],
    ["expo-notifications", { color: "#1e7fd8", defaultChannel: "updates" }],
    ["expo-splash-screen", { image: "./assets/icon.png", backgroundColor: "#0b2350", imageWidth: 160 }],
  ],
  experiments: { typedRoutes: false },
  extra: projectId ? { eas: { projectId } } : {},
};
export default config;
