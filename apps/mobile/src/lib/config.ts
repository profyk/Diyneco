import Constants from "expo-constants";

export const API_URL = (process.env.EXPO_PUBLIC_API_URL ?? "https://diyneco-production.up.railway.app").replace(/\/$/, "");
export const SITE_URL = (process.env.EXPO_PUBLIC_SITE_URL ?? "https://diyneco-marketplace.vercel.app").replace(/\/$/, "");
export const PROJECT_ID: string | undefined = Constants.expoConfig?.extra?.eas?.projectId;
