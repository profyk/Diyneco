"use client";

/** Browser calls to the API for travellers (D106). The access token lives in memory only; the
 * refresh token is an HttpOnly cookie the API sets, so scripts can never read it. */
import { API_URL } from "./config";

let access: string | null = null;
let refreshing: Promise<boolean> | null = null;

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

export function setAccess(token: string | null): void {
  access = token;
}

export async function refresh(): Promise<boolean> {
  if (!refreshing) {
    refreshing = (async () => {
      try {
        const res = await fetch(`${API_URL}/api/v1/customer/auth/refresh`, {
          method: "POST",
          credentials: "include",
          headers: { "Content-Type": "application/json" },
          body: "{}",
        });
        if (!res.ok) {
          access = null;
          return false;
        }
        access = (await res.json()).access_token;
        return true;
      } catch {
        return false;
      } finally {
        setTimeout(() => (refreshing = null), 0);
      }
    })();
  }
  return refreshing;
}

export async function call<T>(method: string, path: string, body?: unknown, opts: { idem?: boolean | string; retry?: boolean } = {}): Promise<T> {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  if (access) headers.Authorization = `Bearer ${access}`;
  if (opts.idem) headers["Idempotency-Key"] = typeof opts.idem === "string" ? opts.idem : crypto.randomUUID();
  const res = await fetch(`${API_URL}/api/v1${path}`, {
    method,
    headers,
    credentials: "include",
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (res.status === 401 && opts.retry !== false && access !== null && (await refresh())) {
    return call<T>(method, path, body, { idem: headers["Idempotency-Key"], retry: false });
  }
  if (res.status === 204) return undefined as T;
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const e = data?.error ?? {};
    throw new ApiProblem(res.status, e.code ?? "ERROR", e.message ?? "Something went wrong. Please try again.", e.details ?? {});
  }
  return data as T;
}

/** Saves a PDF the API sends only to its owner. */
export async function savePdf(path: string, name: string, retry = true): Promise<void> {
  const res = await fetch(`${API_URL}/api/v1${path}`, {
    credentials: "include",
    headers: access ? { Authorization: `Bearer ${access}` } : {},
  });
  if (res.status === 401 && retry && (await refresh())) return savePdf(path, name, false);
  if (!res.ok) {
    const e = (await res.json().catch(() => ({})))?.error ?? {};
    throw new ApiProblem(res.status, e.code ?? "ERROR", e.message ?? "Something went wrong. Please try again.");
  }
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function problemText(e: unknown): string {
  if (e instanceof ApiProblem) {
    const fields = (e.details?.fields as { problem: string }[] | undefined) ?? [];
    return fields.length ? fields.map((f) => f.problem).join(" ") : e.message;
  }
  return "We could not reach Diyneco. Check your connection and try again.";
}
