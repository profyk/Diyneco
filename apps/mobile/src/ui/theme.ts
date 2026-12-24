import { useColorScheme } from "react-native";

/** The same colours as packages/shared-ui/src/tokens.css. */
const light = {
  bg: "#f3f6fa", surface: "#ffffff", surface2: "#f7f9fc", ink: "#0b1f3f", muted: "#5a6a82", line: "#dce3ed", brand: "#0b2350", onBrand: "#ffffff",
  blue: "#1a6fbe", tint: "#e8f1fb", warn: "#9a5b07", warnBg: "#fdf3e1", crit: "#b23a32", critBg: "#fbe9e7", good: "#0f7a4d", goodBg: "#e4f5ec",
};
const dark: typeof light = {
  bg: "#0a1222", surface: "#111c31", surface2: "#0e182b", ink: "#e5ecf6", muted: "#93a3bb", line: "#24324d", brand: "#2468b4", onBrand: "#ffffff",
  blue: "#5aa6f0", tint: "#132a47", warn: "#f0b661", warnBg: "#3a2a10", crit: "#f08a80", critBg: "#3a1714", good: "#3cc98a", goodBg: "#0f2e22",
};
export type Colours = typeof light;
export const useColours = (): Colours => (useColorScheme() === "dark" ? dark : light);
