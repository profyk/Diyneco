import { useRouter } from "expo-router";
import { useEffect, useState } from "react";
import { Linking } from "react-native";

import { call, type Schemas } from "@/lib/api";
import { SITE_URL } from "@/lib/config";
import { showTime } from "@/lib/dates";
import { readLink } from "@/lib/links";
import { type PushState, syncPush } from "@/lib/push";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { Button, Card, Loading, Notice, Screen, SignInNeeded, T } from "@/ui";

export function PushCard() {
  const { w } = useSession();
  const [state, setState] = useState<PushState | null>(null);
  useEffect(() => {
    syncPush().then(setState).catch(() => setState(null));
  }, []);
  if (state === "ask") {
    return (
      <Card>
        <T kind="strong">{w.push_title}</T>
        <T kind="muted">{w.push_text}</T>
        <Button title={w.push_on} onPress={() => void syncPush(true).then(setState).catch(() => undefined)} />
      </Card>
    );
  }
  if (state === "denied") {
    return (
      <Card>
        <T kind="muted">{w.push_off}</T>
        <Button tone="secondary" title={w.push_settings} onPress={() => void Linking.openSettings()} />
      </Card>
    );
  }
  return null;
}

export default function Alerts() {
  const { customer, locale, w } = useSession();
  const router = useRouter();
  const { data, problem, reload } = useApi<Schemas["NotificationList"]>(customer ? "/customer/notifications" : null, 30_000);
  const unread = data?.unread ?? 0;
  // Opening the list is reading it.
  useEffect(() => {
    if (unread) void call("POST", "/customer/notifications/read").catch(() => undefined);
  }, [unread]);
  return (
    <Screen top onRefresh={reload}>
      <T kind="title">{w.alerts}</T>
      {!customer ? <SignInNeeded next="/alerts" /> : (
        <>
          <PushCard />
          {data ? <Notice text={problem} /> : <Loading problem={problem} retry={reload} />}
          {data && !data.data.length ? <T kind="muted">{w.no_alerts}</T> : null}
          {data?.data.map((n) => {
            const to = n.link ? readLink(n.link, SITE_URL) : null;
            return (
              <Card key={n.id} label={`${n.title}. ${n.body}`} onPress={to?.screen === "path" ? () => router.push(to.path as "/account") : undefined}>
                <T kind="strong">{n.read_at ? "" : "● "}{n.title}</T>
                <T>{n.body}</T>
                <T kind="small">{showTime(n.created_at, locale)}</T>
              </Card>
            );
          })}
        </>
      )}
    </Screen>
  );
}
