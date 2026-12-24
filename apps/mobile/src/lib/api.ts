/** Calls to the Diyneco API. The access token lives in memory; the refresh token is kept in the
 * phone's Keychain or Keystore and changes each time it is used. */
import * as Crypto from "expo-crypto";
import * as SecureStore from "expo-secure-store";
import type { components } from "@diyneco/shared-types";

import { API_URL } from "./config";

export type Schemas = components["schemas"];
export type Tokens = Schemas["CustomerTokens"];

const KEY = "diyneco.refresh";
const KEEP: SecureStore.SecureStoreOptions = { keychainAccessible: SecureStore.AFTER_FIRST_UNLOCK_THIS_DEVICE_ONLY };
const TIMEOUT_MS = 20_000;

let access: string | null = null;
let refreshing: Promise<"ok" | "signed_out" | "offline"> | null = null;
let onSignedOut: () => void = () => undefined;

export class ApiProblem extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public details: Record<string, unknown> = {},
  ) {
    super(message);
  }
}

export const whenSignedOut = (fn: () => void): void => void (onSignedOut = fn);
export const newKey = (): string => Crypto.randomUUID();

export async function keepTokens(t: Tokens): Promise<void> {
  access = t.access_token;
  if (t.refresh_token) await SecureStore.setItemAsync(KEY, t.refresh_token, KEEP);
}

export async function dropTokens(): Promise<void> {
  access = null;
  await SecureStore.deleteItemAsync(KEY);
}

async function send(path: string, init: RequestInit): Promise<Response> {
  const stop = new AbortController();
  const timer = setTimeout(() => stop.abort(), TIMEOUT_MS);
  try {
    return await fetch(`${API_URL}/api/v1${path}`, { ...init, signal: stop.signal });
  } catch {
    throw new ApiProblem(0, "OFFLINE", "We could not reach Diyneco. Check your connection and try again.");
  } finally {
    clearTimeout(timer);
  }
}

/** One refresh at a time: using the same token twice would sign the traveller out. */
export function refresh(): Promise<"ok" | "signed_out" | "offline"> {
  refreshing ??= (async () => {
    try {
      const token = await SecureStore.getItemAsync(KEY);
      if (!token) return "signed_out";
      const res = await send("/customer/auth/refresh", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh_token: token }),
      });
      if (res.status === 401) {
        await dropTokens();
        return "signed_out";
      }
      if (!res.ok) return "offline";
      await keepTokens((await res.json()) as Tokens);
      return "ok";
    } catch {
      return "offline"; // keeps the sign-in for when the connection is back
    } finally {
      refreshing = null;
    }
  })();
  return refreshing;
}

export async function call<T>(method: string, path: string, body?: unknown, opts: { key?: string; retry?: boolean } = {}): Promise<T> {
  const headers: Record<string, string> = { "Content-Type": "application/json", Accept: "application/json" };
  if (access) headers.Authorization = `Bearer ${access}`;
  if (opts.key) headers["Idempotency-Key"] = opts.key;
  const res = await send(path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
  if (res.status === 401 && access && opts.retry !== false) {
    const state = await refresh();
    if (state === "ok") return call<T>(method, path, body, { ...opts, retry: false });
    if (state === "signed_out") onSignedOut();
  }
  if (res.status === 204) return undefined as T;
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    const e = data?.error;
    throw new ApiProblem(res.status, e?.code ?? "ERROR", e?.message ?? "Something went wrong. Please try again.", e?.details ?? {});
  }
  return data as T;
}

export const problemText = (e: unknown): string => (e instanceof ApiProblem ? e.message : "Something went wrong. Please try again.");

export function query(path: string, q: Record<string, string | number | undefined | null>): string {
  const p = Object.entries(q).filter(([, v]) => v !== undefined && v !== null && v !== "");
  return p.length ? `${path}?${p.map(([k, v]) => `${k}=${encodeURIComponent(String(v))}`).join("&")}` : path;
}
