"use client";

import { connectRealtime, type RealtimeStatus } from "@diyneco/api-client";
import { AppShell, Badge, Button, cn, EmptyState, Icon, type NavGroup, Spinner } from "@diyneco/shared-ui";
import { useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { type ReactNode, useEffect, useRef, useState } from "react";

import { EnrolScreen, LoginScreen } from "./auth-screens";
import { API_URL } from "./config";
import { NAV, ROLE_NAMES } from "./nav";
import { PageSearch } from "./PageSearch";
import { useSession } from "./session";

export function Gate({ children }: { children: ReactNode }) {
  const { state, signOut } = useSession();
  const pathname = usePathname();
  // An invited person has no account to sign in with yet (D71).
  if (pathname === "/accept-invite") return <>{children}</>;
  if (state.status === "loading") {
    return (
      <main className="flex min-h-dvh items-center justify-center">
        <Spinner className="size-8 text-muted" />
      </main>
    );
  }
  if (state.status === "signed-out") return <LoginScreen />;
  if (state.status === "mfa-enrol") return <EnrolScreen />;
  if (state.me.kind !== "platform") {
    return (
      <main className="flex min-h-dvh flex-col items-center justify-center gap-4 p-6 text-center">
        <h1 className="font-display text-2xl font-semibold">This is the Diyneco staff panel</h1>
        <p className="max-w-md text-muted">Hotel accounts use the Merchant app.</p>
        <Button onClick={() => void signOut()}>Sign out</Button>
      </main>
    );
  }
  return <Shell>{children}</Shell>;
}

function useLive(): RealtimeStatus {
  const qc = useQueryClient();
  const { accessToken } = useSession();
  const [status, setStatus] = useState<RealtimeStatus>("connecting");
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(() => {
    const rt = connectRealtime({
      baseUrl: API_URL,
      getToken: accessToken,
      onEvent: () => {
        if (timer.current) return;
        timer.current = setTimeout(() => {
          timer.current = null;
          void qc.invalidateQueries();
        }, 2000);
      },
      onStatus: setStatus,
    });
    return () => rt.close();
  }, [accessToken, qc]);
  return status;
}

function Shell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const { state, can, signOut } = useSession();
  const live = useLive();
  if (state.status !== "signed-in") return null;
  // An address typed by hand gets a plain answer, not an empty screen; the API refuses it too.
  const entry = NAV.flatMap((g) => g.items).find((n) => n.href !== "/" && (pathname === n.href || pathname.startsWith(`${n.href}/`)));
  const blocked = entry !== undefined && entry.perm !== undefined && !can(entry.perm);
  const groups: NavGroup[] = NAV.map((g) => ({
    title: g.title,
    items: g.items.filter((n) => !n.perm || can(n.perm)).map(({ href, label, icon }) => ({ href, label, icon })),
  }));
  return (
    <AppShell
      product="Admin"
      context={
        <p className="flex items-center gap-2 rounded-xl bg-surface-2 px-3 py-2.5 text-xs text-muted">
          <Icon name="shield" className="size-4 shrink-0 text-teal" />
          Aggregates only. Guest data is never shown here.
        </p>
      }
      groups={groups}
      pathname={pathname}
      link={Link}
      user={{ name: state.me.user?.name ?? "", detail: state.me.roles.map((r) => ROLE_NAMES[r] ?? r).join(", ") }}
      onSignOut={() => void signOut()}
      topbar={<PageSearch pages={groups.flatMap((g) => g.items)} />}
      status={
        <Badge tone={live === "live" ? "good" : "warn"} className="gap-1.5">
          <span className={cn("size-1.5 rounded-full", live === "live" ? "animate-pulse bg-good" : "bg-warn")} aria-hidden />
          {live === "live" ? "Live" : "Connecting…"}
        </Badge>
      }
    >
      {blocked ? <EmptyState title="This page isn't part of your role" body="Ask the Diyneco owner if you need it." /> : children}
    </AppShell>
  );
}
