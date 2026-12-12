import { cookies, headers } from "next/headers";

import { isLocale, type Locale, LOCALE_COOKIE } from "./i18n";

/** The visitor's chosen language, else their browser's, else English. */
export async function currentLocale(): Promise<Locale> {
  const chosen = (await cookies()).get(LOCALE_COOKIE)?.value;
  if (isLocale(chosen)) return chosen;
  const accept = (await headers()).get("accept-language") ?? "";
  const first = accept.split(",")[0]?.trim().slice(0, 2).toLowerCase();
  return isLocale(first) ? first : "en";
}
