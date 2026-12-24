import { useLocalSearchParams, useRouter } from "expo-router";
import { useEffect, useState } from "react";
import { View } from "react-native";

import { ApiProblem, problemText, type Tokens } from "@/lib/api";
import * as auth from "@/lib/auth";
import { useSession } from "@/lib/session";
import { Button, Input, Notice, PasswordInput, Screen, T } from "@/ui";

type Step = "in" | "up" | "code" | "forgot" | "reset";

export default function SignIn() {
  const { t, w, accept } = useSession();
  const router = useRouter();
  const { next } = useLocalSearchParams<{ next?: string }>();
  const [step, setStep] = useState<Step>("in");
  const [others, setOthers] = useState<auth.Provider[]>([]);
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  useEffect(() => {
    auth.providers().then(setOthers).catch((e) => setProblem(e instanceof ApiProblem && e.status === 404 ? w.not_ready : problemText(e)));
  }, [w.not_ready]);

  const go = (s: Step) => {
    setProblem(null);
    setCode("");
    setPassword("");
    setStep(s);
  };
  const run = async (name: string, work: () => Promise<Tokens | null | void>) => {
    setBusy(name);
    setProblem(null);
    try {
      const tokens = await work();
      if (!tokens) return;
      const c = await accept(tokens);
      // A new traveller fills the form first (the root layout opens it), then carries on.
      if (router.canGoBack()) router.back();
      else router.replace("/");
      if (next && c.profile_complete) router.push(next as "/");
    } catch (e) {
      if (e instanceof ApiProblem && e.details.reason === "email_unverified") {
        go("code");
        void auth.resendCode(email.trim()).catch(() => undefined);
      } else setProblem(problemText(e));
    } finally {
      setBusy(null);
    }
  };
  const mail = email.trim();
  const emailInput = <Input label={t.email} value={email} onChangeText={setEmail} keyboardType="email-address" autoCapitalize="none" autoCorrect={false} autoComplete="email" textContentType="username" />;
  const codeInput = <Input label={t.code} value={code} onChangeText={(x) => setCode(x.replace(/\D/g, "").slice(0, 6))} keyboardType="number-pad" autoComplete="one-time-code" textContentType="oneTimeCode" style={{ fontSize: 24, letterSpacing: 8 }} />;
  const newPassword = (label: string) => <PasswordInput label={label} hint={w.password_rule} value={password} onChangeText={setPassword} autoComplete="new-password" textContentType="newPassword" />;
  return (
    <Screen>
      <T kind="title">{step === "up" ? t.sign_up : step === "code" ? t.verify : step === "forgot" || step === "reset" ? w.new_password : t.sign_in}</T>
      <Notice text={problem} />
      {(step === "in" || step === "up") && others.length ? (
        <View style={{ gap: 10 }}>
          {others.map((p) => (
            <Button key={p} tone="secondary" icon={p === "apple" ? "logo-apple" : "logo-google"} title={p === "apple" ? w.with_apple : w.with_google} busy={busy === p} disabled={Boolean(busy)} onPress={() => run(p, () => auth.signInWith(p))} />
          ))}
          <T kind="muted" style={{ textAlign: "center" }}>{w.or}</T>
        </View>
      ) : null}
      {step === "in" ? (
        <>
          {emailInput}
          <PasswordInput label={t.password} value={password} onChangeText={setPassword} autoComplete="current-password" textContentType="password" />
          <Button title={t.sign_in} busy={busy === "in"} disabled={!mail || !password || Boolean(busy)} onPress={() => run("in", () => auth.signIn(mail, password))} />
          <Button tone="plain" title={t.forgot} onPress={() => go("forgot")} />
          <Button tone="plain" title={w.no_account} onPress={() => go("up")} />
        </>
      ) : null}
      {step === "up" ? (
        <>
          <Input label={t.name} value={name} onChangeText={setName} autoComplete="name" textContentType="name" maxLength={120} />
          {emailInput}
          {newPassword(t.password)}
          <T kind="small">{t.privacy_note}</T>
          <Button title={t.sign_up} busy={busy === "up"} disabled={!name.trim() || !mail || password.length < 12 || Boolean(busy)} onPress={() => run("up", async () => { await auth.signUp(name.trim(), mail, password); go("code"); })} />
          <Button tone="plain" title={w.have_account} onPress={() => go("in")} />
        </>
      ) : null}
      {step === "code" ? (
        <>
          <T>{w.code_sent.replace("{e}", mail)}</T>
          {codeInput}
          <Button title={t.verify} busy={busy === "code"} disabled={code.length !== 6 || Boolean(busy)} onPress={() => run("code", () => auth.confirmEmail(mail, code))} />
          <Button tone="plain" title={t.send_new_code} disabled={Boolean(busy)} onPress={() => run("again", () => auth.resendCode(mail))} />
        </>
      ) : null}
      {step === "forgot" ? (
        <>
          {emailInput}
          <Button title={t.send_new_code} busy={busy === "forgot"} disabled={!mail || Boolean(busy)} onPress={() => run("forgot", async () => { await auth.forgot(mail); go("reset"); })} />
          <Button tone="plain" title={w.have_account} onPress={() => go("in")} />
        </>
      ) : null}
      {step === "reset" ? (
        <>
          <T>{w.code_sent.replace("{e}", mail)}</T>
          {codeInput}
          {newPassword(w.new_password)}
          <Button title={w.save_password} busy={busy === "reset"} disabled={code.length !== 6 || password.length < 12 || Boolean(busy)} onPress={() => run("reset", () => auth.resetPassword(mail, code, password))} />
        </>
      ) : null}
    </Screen>
  );
}
