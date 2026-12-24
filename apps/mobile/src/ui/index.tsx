import DateTimePicker, { DateTimePickerAndroid } from "@react-native-community/datetimepicker";
import Ionicons from "@expo/vector-icons/Ionicons";
import { useRouter } from "expo-router";
import { type ReactNode, useState } from "react";
import {
  ActivityIndicator, KeyboardAvoidingView, Platform, Pressable, RefreshControl, ScrollView, Switch, Text, TextInput, type TextInputProps, type TextProps, View,
} from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";

import { showDay, today } from "@/lib/dates";
import { useSession } from "@/lib/session";
import { useColours } from "./theme";

export { useColours } from "./theme";

type Kind = "title" | "heading" | "body" | "strong" | "muted" | "small";
const SIZE: Record<Kind, { fontSize: number; fontWeight: "400" | "600" | "700"; lineHeight: number }> = {
  title: { fontSize: 26, fontWeight: "700", lineHeight: 32 },
  heading: { fontSize: 19, fontWeight: "700", lineHeight: 25 },
  body: { fontSize: 16, fontWeight: "400", lineHeight: 23 },
  strong: { fontSize: 16, fontWeight: "600", lineHeight: 23 },
  muted: { fontSize: 15, fontWeight: "400", lineHeight: 21 },
  small: { fontSize: 13, fontWeight: "400", lineHeight: 18 },
};

export function T({ kind = "body", style, ...rest }: TextProps & { kind?: Kind }) {
  const c = useColours();
  const heading = kind === "title" || kind === "heading";
  return <Text accessibilityRole={heading ? "header" : undefined} style={[SIZE[kind], { color: kind === "muted" || kind === "small" ? c.muted : c.ink }, style]} {...rest} />;
}

/** A scrolling page that keeps the keyboard off the field being typed in. */
export function Screen({ children, onRefresh, footer, top }: { children: ReactNode; onRefresh?: () => Promise<unknown>; footer?: ReactNode; top?: boolean }) {
  const c = useColours();
  const [busy, setBusy] = useState(false);
  return (
    <SafeAreaView edges={top ? ["top", "left", "right"] : ["left", "right", "bottom"]} style={{ flex: 1, backgroundColor: c.bg }}>
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === "ios" ? "padding" : undefined} keyboardVerticalOffset={top ? 0 : 90}>
        <ScrollView
          keyboardShouldPersistTaps="handled"
          contentContainerStyle={{ padding: 16, paddingBottom: 40, gap: 16, width: "100%", maxWidth: 720, alignSelf: "center" }}
          refreshControl={
            onRefresh ? (
              <RefreshControl
                refreshing={busy}
                tintColor={c.muted}
                onRefresh={() => {
                  setBusy(true);
                  void onRefresh().finally(() => setBusy(false));
                }}
              />
            ) : undefined
          }
        >
          {children}
        </ScrollView>
        {footer ? <View style={{ padding: 16, borderTopWidth: 1, borderColor: c.line, backgroundColor: c.surface }}>{footer}</View> : null}
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

export function Card({ children, onPress, label }: { children: ReactNode; onPress?: () => void; label?: string }) {
  const c = useColours();
  const style = { backgroundColor: c.surface, borderColor: c.line, borderWidth: 1, borderRadius: 16, padding: 16, gap: 10 };
  return onPress ? (
    <Pressable accessibilityRole="button" accessibilityLabel={label} onPress={onPress} style={({ pressed }) => [style, pressed && { opacity: 0.8 }]}>
      {children}
    </Pressable>
  ) : (
    <View style={style}>{children}</View>
  );
}

type Tone = "primary" | "secondary" | "danger" | "plain";
export function Button({ title, onPress, tone = "primary", busy, disabled, icon }: { title: string; onPress: () => void; tone?: Tone; busy?: boolean; disabled?: boolean; icon?: keyof typeof Ionicons.glyphMap }) {
  const c = useColours();
  const ink = tone === "primary" ? c.onBrand : tone === "danger" ? c.crit : tone === "plain" ? c.blue : c.ink;
  const off = busy || disabled;
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityState={{ disabled: off, busy }}
      disabled={off}
      onPress={onPress}
      style={({ pressed }) => ({
        minHeight: 50, borderRadius: 12, paddingHorizontal: 18, paddingVertical: 12, flexDirection: "row", gap: 8, alignItems: "center", justifyContent: "center",
        backgroundColor: tone === "primary" ? c.brand : tone === "plain" ? "transparent" : c.surface,
        borderWidth: tone === "secondary" || tone === "danger" ? 1 : 0, borderColor: tone === "danger" ? c.crit : c.line, opacity: off ? 0.5 : pressed ? 0.8 : 1,
      })}
    >
      {busy ? <ActivityIndicator color={ink} /> : icon ? <Ionicons name={icon} size={20} color={ink} /> : null}
      <Text style={{ color: ink, fontSize: 16, fontWeight: "600", textAlign: "center", flexShrink: 1 }}>{title}</Text>
    </Pressable>
  );
}

export function Chip({ title, on, onPress, disabled }: { title: string; on?: boolean; onPress: () => void; disabled?: boolean }) {
  const c = useColours();
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityState={{ selected: on, disabled }}
      disabled={disabled}
      onPress={onPress}
      style={{ minHeight: 44, borderRadius: 22, paddingHorizontal: 16, justifyContent: "center", borderWidth: 1, borderColor: on ? c.brand : c.line, backgroundColor: on ? c.brand : c.surface, opacity: disabled ? 0.4 : 1 }}
    >
      <Text style={{ color: on ? c.onBrand : c.ink, fontSize: 15, fontWeight: "600" }}>{title}</Text>
    </Pressable>
  );
}

export const Wrap = ({ children }: { children: ReactNode }) => <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8 }}>{children}</View>;
export const Strip = ({ children }: { children: ReactNode }) => (
  <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: 8 }}>
    {children}
  </ScrollView>
);

export function Input({ label, hint, right, style, ...rest }: TextInputProps & { label: string; hint?: string; right?: ReactNode }) {
  const c = useColours();
  return (
    <View style={{ gap: 6 }}>
      <T kind="strong" style={{ fontSize: 14 }}>{label}</T>
      <View style={{ flexDirection: "row", alignItems: "center", borderWidth: 1, borderColor: c.line, borderRadius: 12, backgroundColor: c.surface }}>
        <TextInput
          accessibilityLabel={label}
          accessibilityHint={hint}
          placeholderTextColor={c.muted}
          style={[{ flex: 1, minHeight: 50, paddingHorizontal: 14, paddingVertical: 10, fontSize: 16, color: c.ink }, rest.multiline && { minHeight: 90, textAlignVertical: "top" }, style]}
          {...rest}
        />
        {right}
      </View>
      {hint ? <T kind="small">{hint}</T> : null}
    </View>
  );
}

/** Every password in the app can be shown and hidden. */
export function PasswordInput(props: TextInputProps & { label: string; hint?: string }) {
  const c = useColours();
  const { w } = useSession();
  const [shown, setShown] = useState(false);
  return (
    <Input
      autoCapitalize="none"
      autoCorrect={false}
      secureTextEntry={!shown}
      {...props}
      right={
        <Pressable accessibilityRole="button" accessibilityLabel={shown ? w.hide : w.show} hitSlop={8} onPress={() => setShown(!shown)} style={{ padding: 12 }}>
          <Ionicons name={shown ? "eye-off-outline" : "eye-outline"} size={22} color={c.muted} />
        </Pressable>
      }
    />
  );
}

export function DateField({ label, value, min, onChange }: { label: string; value: string; min?: string; onChange: (day: string) => void }) {
  const c = useColours();
  const { locale } = useSession();
  const [open, setOpen] = useState(false);
  const toDate = (day: string) => {
    const [y = 0, m = 1, d = 1] = day.split("-").map(Number);
    return new Date(y, m - 1, d);
  };
  const picked = (d?: Date) => d && onChange(`${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`);
  const minimumDate = toDate(min ?? today());
  return (
    <View style={{ gap: 6, flex: 1 }}>
      <T kind="strong" style={{ fontSize: 14 }}>{label}</T>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel={`${label}: ${showDay(value, locale)}`}
        onPress={() =>
          Platform.OS === "android"
            ? DateTimePickerAndroid.open({ value: toDate(value), minimumDate, mode: "date", onChange: (e, d) => e.type === "set" && picked(d) })
            : setOpen(!open)
        }
        style={{ minHeight: 50, borderWidth: 1, borderColor: c.line, borderRadius: 12, paddingHorizontal: 14, justifyContent: "center", backgroundColor: c.surface }}
      >
        <T>{showDay(value, locale)}</T>
      </Pressable>
      {open && Platform.OS === "ios" ? <DateTimePicker value={toDate(value)} minimumDate={minimumDate} mode="date" display="inline" onChange={(_, d) => { setOpen(false); picked(d); }} /> : null}
    </View>
  );
}

export function Stepper({ label, value, min, max, onChange }: { label: string; value: number; min: number; max: number; onChange: (n: number) => void }) {
  const c = useColours();
  const { w } = useSession();
  const side = (n: number, icon: "remove" | "add", name: string) => (
    <Pressable accessibilityRole="button" accessibilityLabel={`${label}: ${name}`} disabled={n < min || n > max} onPress={() => onChange(n)} style={{ width: 44, height: 44, borderRadius: 22, borderWidth: 1, borderColor: c.line, alignItems: "center", justifyContent: "center", opacity: n < min || n > max ? 0.35 : 1 }}>
      <Ionicons name={icon} size={20} color={c.ink} />
    </Pressable>
  );
  return (
    <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: 10 }}>
      <T>{label}</T>
      <View style={{ flexDirection: "row", alignItems: "center", gap: 14 }}>
        {side(value - 1, "remove", w.less)}
        <T kind="strong" accessibilityLiveRegion="polite" style={{ minWidth: 22, textAlign: "center" }}>{value}</T>
        {side(value + 1, "add", w.more)}
      </View>
    </View>
  );
}

export function Toggle({ label, value, onChange, disabled }: { label: string; value: boolean; onChange: (v: boolean) => void; disabled?: boolean }) {
  const c = useColours();
  return (
    <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: 14, minHeight: 44 }}>
      <T style={{ flex: 1 }}>{label}</T>
      <Switch accessibilityLabel={label} value={value} disabled={disabled} onValueChange={onChange} trackColor={{ true: c.blue, false: c.line }} />
    </View>
  );
}

export function Notice({ text, tone = "crit" }: { text: string | null | undefined; tone?: "crit" | "good" | "warn" }) {
  const c = useColours();
  if (!text) return null;
  return (
    <View accessibilityRole="alert" accessibilityLiveRegion="polite" style={{ borderRadius: 12, padding: 14, backgroundColor: c[`${tone}Bg`] }}>
      <T style={{ color: c[tone] }}>{text}</T>
    </View>
  );
}

export function Row({ label, value, strong }: { label: string; value: string; strong?: boolean }) {
  return (
    <View style={{ flexDirection: "row", justifyContent: "space-between", gap: 12 }}>
      <T kind={strong ? "strong" : "muted"} style={{ flex: 1 }}>{label}</T>
      <T kind={strong ? "strong" : "body"} style={{ fontVariant: ["tabular-nums"] }}>{value}</T>
    </View>
  );
}

/** Shown while the first answer is on its way, or with the reason and a way to try again. */
export function Loading({ problem, retry }: { problem?: string | null; retry?: () => void }) {
  const { w } = useSession();
  const c = useColours();
  if (!problem) return <ActivityIndicator style={{ marginTop: 40 }} color={c.blue} />;
  return (
    <View style={{ gap: 12 }}>
      <Notice text={problem} />
      {retry ? <Button tone="secondary" title={w.again} onPress={retry} /> : null}
    </View>
  );
}

export function SignInNeeded({ next }: { next: string }) {
  const { t, w } = useSession();
  const router = useRouter();
  return (
    <Card>
      <T>{w.please_sign_in}</T>
      <Button title={t.sign_in} onPress={() => router.push({ pathname: "/auth", params: { next } })} />
    </Card>
  );
}
