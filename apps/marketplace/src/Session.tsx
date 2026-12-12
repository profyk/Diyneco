"use client";

import type { components } from "@diyneco/api-client";
import { createContext, type ReactNode, useCallback, useContext, useEffect, useMemo, useState } from "react";

import { call, refresh, setAccess } from "./client";
import type { Key, Locale } from "./i18n";

type Customer = components["schemas"]["CustomerOut"];
type Tokens = components["schemas"]["CustomerTokens"];

type Ctx = {
  customer: Customer | null;
  ready: boolean;
  locale: Locale;
  t: Record<Key, string>;
  signIn: (email: string, password: string) => Promise<void>;
  verify: (email: string, code: string) => Promise<void>;
  signOut: () => Promise<void>;
  reload: () => Promise<void>;
};

const SessionContext = createContext<Ctx | null>(null);

export function SessionProvider({ children, locale, t }: { children: ReactNode; locale: Locale; t: Record<Key, string> }) {
  const [customer, setCustomer] = useState<Customer | null>(null);
  const [ready, setReady] = useState(false);

  const reload = useCallback(async () => {
    try {
      setCustomer(await call<Customer>("GET", "/customer/me"));
    } catch {
      setCustomer(null);
    }
  }, []);

  useEffect(() => {
    (async () => {
      if (await refresh()) await reload();
      setReady(true);
    })();
  }, [reload]);

  const accept = useCallback((tokens: Tokens) => {
    setAccess(tokens.access_token);
    setCustomer(tokens.customer);
  }, []);

  const value = useMemo<Ctx>(
    () => ({
      customer,
      ready,
      locale,
      t,
      signIn: async (email, password) => accept(await call<Tokens>("POST", "/customer/auth/login", { email, password })),
      verify: async (email, code) => accept(await call<Tokens>("POST", "/customer/auth/verify", { email, code })),
      signOut: async () => {
        try {
          await call("POST", "/customer/auth/logout");
        } finally {
          setAccess(null);
          setCustomer(null);
        }
      },
      reload,
    }),
    [customer, ready, locale, t, accept, reload],
  );
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useSession(): Ctx {
  const ctx = useContext(SessionContext);
  if (!ctx) throw new Error("useSession outside SessionProvider");
  return ctx;
}
