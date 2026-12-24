/** Signing in (D122). Where the API uses Supabase Auth, Supabase proves who the traveller is
 * (Google, Apple, or email and password) and the API swaps that proof for its own session; the
 * Supabase session is then closed. Elsewhere (development) the API's own sign-in is used. */
import { createClient, type SupabaseClient } from "@supabase/supabase-js";
import * as Apple from "expo-apple-authentication";
import * as Crypto from "expo-crypto";
import * as Linking from "expo-linking";
import * as WebBrowser from "expo-web-browser";
import { Platform } from "react-native";

import { ApiProblem, call, type Schemas, type Tokens } from "./api";

export type Options = Schemas["SignInOptions"];
export type Provider = "google" | "apple";
let known: { options: Options; client: SupabaseClient | null } | null = null;

async function setup() {
  if (known) return known;
  const options = await call<Options>("GET", "/customer/auth/options");
  const client = options.supabase
    ? createClient(options.supabase.url, options.supabase.publishable_key, {
        auth: { persistSession: false, autoRefreshToken: false, detectSessionInUrl: false, flowType: "pkce" },
      })
    : null;
  known = { options, client };
  return known;
}

export async function providers(): Promise<Provider[]> {
  const s = (await setup()).options.supabase;
  return s ? ([s.apple && "apple", s.google && "google"].filter(Boolean) as Provider[]) : [];
}

function check(error: { message: string; code?: string } | null): void {
  if (!error) return;
  const words: Record<string, string> = {
    invalid_credentials: "The email or password is not right.",
    otp_expired: "That code is not right or has expired. Ask for a new one.",
    weak_password: "Choose a longer password that is harder to guess.",
    same_password: "Choose a password you have not used here before.",
    over_email_send_rate_limit: "Too many emails. Wait a minute and try again.",
    over_request_rate_limit: "Too many attempts. Wait a minute and try again.",
  };
  const details = error.code === "email_not_confirmed" ? { reason: "email_unverified" } : {};
  throw new ApiProblem(400, "SIGN_IN", words[error.code ?? ""] ?? "We could not sign you in. Please try again.", details);
}

/** Swaps the Supabase session for Diyneco's, then closes Supabase's. */
async function enter(c: SupabaseClient, token: string | undefined, endOthers = false): Promise<Tokens> {
  if (!token) throw new ApiProblem(400, "SIGN_IN", "We could not sign you in. Please try again.");
  const tokens = await call<Tokens>("POST", "/customer/auth/supabase", { access_token: token, end_other_sessions: endOthers });
  await c.auth.signOut({ scope: endOthers ? "global" : "local" }).catch(() => undefined);
  return tokens;
}

export async function signIn(email: string, password: string): Promise<Tokens> {
  const { client: c } = await setup();
  if (!c) return call<Tokens>("POST", "/customer/auth/login", { email, password });
  const { data, error } = await c.auth.signInWithPassword({ email, password });
  check(error);
  return enter(c, data.session?.access_token);
}

export async function signUp(name: string, email: string, password: string): Promise<void> {
  const { client: c } = await setup();
  if (!c) return void (await call("POST", "/customer/auth/register", { name, email, password }));
  const { error } = await c.auth.signUp({ email, password, options: { data: { full_name: name } } });
  check(error);
}

export async function confirmEmail(email: string, code: string): Promise<Tokens> {
  const { client: c } = await setup();
  if (!c) return call<Tokens>("POST", "/customer/auth/verify", { email, code });
  const { data, error } = await c.auth.verifyOtp({ email, token: code, type: "email" });
  check(error);
  return enter(c, data.session?.access_token);
}

export async function resendCode(email: string): Promise<void> {
  const { client: c } = await setup();
  if (!c) return void (await call("POST", "/customer/auth/resend", { email }));
  check((await c.auth.resend({ type: "signup", email })).error);
}

export async function forgot(email: string): Promise<void> {
  const { client: c } = await setup();
  if (!c) return void (await call("POST", "/customer/auth/forgot", { email }));
  check((await c.auth.resetPasswordForEmail(email)).error);
}

/** A new password signs every other phone and browser out. */
export async function resetPassword(email: string, code: string, password: string): Promise<Tokens> {
  const { client: c } = await setup();
  if (!c) {
    await call("POST", "/customer/auth/reset", { email, code, password });
    return signIn(email, password);
  }
  const { data, error } = await c.auth.verifyOtp({ email, token: code, type: "recovery" });
  check(error);
  check((await c.auth.updateUser({ password })).error);
  return enter(c, data.session?.access_token, true);
}

/** Null when the traveller closed the window. */
export async function signInWith(provider: Provider): Promise<Tokens | null> {
  const { client: c } = await setup();
  if (!c) return null;
  if (provider === "apple" && Platform.OS === "ios") {
    const nonce = Crypto.randomUUID();
    let proof: Apple.AppleAuthenticationCredential;
    try {
      proof = await Apple.signInAsync({
        requestedScopes: [Apple.AppleAuthenticationScope.FULL_NAME, Apple.AppleAuthenticationScope.EMAIL],
        nonce: await Crypto.digestStringAsync(Crypto.CryptoDigestAlgorithm.SHA256, nonce),
      });
    } catch (e) {
      if ((e as { code?: string }).code === "ERR_REQUEST_CANCELED") return null;
      throw e;
    }
    const { data, error } = await c.auth.signInWithIdToken({ provider: "apple", token: proof.identityToken ?? "", nonce });
    check(error);
    return enter(c, data.session?.access_token);
  }
  // Everyone else signs in on the provider's own page, in the phone's browser.
  const redirectTo = Linking.createURL("auth/callback");
  const { data, error } = await c.auth.signInWithOAuth({ provider, options: { redirectTo, skipBrowserRedirect: true } });
  check(error);
  const result = await WebBrowser.openAuthSessionAsync(data.url ?? "", redirectTo);
  if (result.type !== "success") return null;
  const code = new URL(result.url).searchParams.get("code");
  if (!code) throw new ApiProblem(400, "SIGN_IN", "We could not sign you in. Please try again.");
  const done = await c.auth.exchangeCodeForSession(code);
  check(done.error);
  return enter(c, done.data.session?.access_token);
}
