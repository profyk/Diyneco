import AsyncStorage from "@react-native-async-storage/async-storage";
import { dict, isLocale, type Key, type Locale } from "@words/i18n";
import { getLocales } from "expo-localization";
import { createContext, type ReactNode, useCallback, useContext, useEffect, useMemo, useState } from "react";

import { call, dropTokens, keepTokens, refresh, type Schemas, type Tokens, whenSignedOut } from "./api";
import { forgetPush, syncPush } from "./push";
import { appWords } from "./words";

type Customer = Schemas["CustomerOut"];
type Ctx = {
  customer: Customer | null;
  ready: boolean;
  locale: Locale;
  t: Record<Key, string>;
  w: ReturnType<typeof appWords>;
  accept: (tokens: Tokens) => Promise<Customer>;
  signOut: () => Promise<void>;
  reload: () => Promise<void>;
  setCustomer: (c: Customer) => void;
  setLocale: (l: Locale) => void;
};
const Session = createContext<Ctx | null>(null);
const LANGUAGE = "diyneco.language";

export function SessionProvider({ children }: { children: ReactNode }) {
  const [customer, setCustomer] = useState<Customer | null>(null);
  const [ready, setReady] = useState(false);
  const phone = getLocales()[0]?.languageCode;
  const [locale, change] = useState<Locale>(isLocale(phone) ? phone : "en");
  const setLocale = useCallback((l: Locale) => {
    change(l);
    void AsyncStorage.setItem(LANGUAGE, l);
  }, []);
  const reload = useCallback(async () => setCustomer(await call<Customer>("GET", "/customer/me")), []);
  useEffect(() => {
    whenSignedOut(() => setCustomer(null));
    (async () => {
      const kept = await AsyncStorage.getItem(LANGUAGE).catch(() => null);
      if (isLocale(kept)) change(kept);
      try {
        if ((await refresh()) === "ok") {
          await reload();
          void syncPush().catch(() => undefined);
        }
      } catch {
        // Offline: the app opens signed out and signs in again with the next refresh.
      }
      setReady(true);
    })();
  }, [reload]);
  const accept = useCallback(async (tokens: Tokens) => {
    await keepTokens(tokens);
    setCustomer(tokens.customer);
    void syncPush().catch(() => undefined);
    return tokens.customer;
  }, []);
  const signOut = useCallback(async () => {
    await forgetPush();
    await call("POST", "/customer/auth/logout").catch(() => undefined);
    await dropTokens();
    setCustomer(null);
  }, []);
  const value = useMemo<Ctx>(
    () => ({ customer, ready, locale, t: dict(locale), w: appWords(locale), accept, signOut, reload, setCustomer, setLocale }),
    [customer, ready, locale, accept, signOut, reload, setLocale],
  );
  return <Session.Provider value={value}>{children}</Session.Provider>;
}

export function useSession(): Ctx {
  const ctx = useContext(Session);
  if (!ctx) throw new Error("useSession outside SessionProvider");
  return ctx;
}
