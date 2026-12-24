import { SITE_URL } from "@/lib/config";
import { readLink } from "@/lib/links";

/** Links from the marketplace website that open in the app. Codes come after the #. */
export function redirectSystemPath({ path }: { path: string; initial: boolean }): string {
  if (!path.startsWith("https://")) return path;
  const target = readLink(path, SITE_URL);
  if (target?.screen === "table") return `/table?token=${encodeURIComponent(target.token)}`;
  if (target?.screen === "stay") return `/my-stay?code=${encodeURIComponent(target.code)}`;
  return target ? target.path : "/";
}
