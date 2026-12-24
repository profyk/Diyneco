/** Addresses the app may open by itself: from a QR code, a link or a notification. Anything else
 * is ignored, so a stranger's QR code or message can never send a guest to another site. */
export type Target = { screen: "table"; token: string } | { screen: "stay"; code: string } | { screen: "path"; path: string };

const PATHS = ["/my-stay", "/account", "/alerts", "/help"];

export function readLink(raw: string, site: string): Target | null {
  const text = raw.trim();
  if (text.startsWith("/")) return PATHS.includes(text) ? { screen: "path", path: text } : null;
  let url: URL;
  try {
    url = new URL(text);
  } catch {
    // The room tablet's code can be typed or scanned as plain letters and numbers.
    const code = text.toUpperCase().replace(/[\s-]/g, "");
    return /^[A-Z0-9]{8,12}$/.test(code) ? { screen: "stay", code } : null;
  }
  if (url.origin !== new URL(site).origin) return null;
  const hash = new URLSearchParams(url.hash.slice(1));
  if (url.pathname === "/table" && hash.get("t")) return { screen: "table", token: hash.get("t")! };
  if (url.pathname === "/my-stay" && hash.get("code")) return { screen: "stay", code: hash.get("code")! };
  return PATHS.includes(url.pathname) ? { screen: "path", path: url.pathname } : null;
}
