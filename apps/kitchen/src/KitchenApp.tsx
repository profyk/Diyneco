"use client";

import { connectRealtime, ok, type RealtimeStatus, setDisplayLocale } from "@diyneco/api-client";
import { ApiGate, Badge, Button, ErrorNotice, Spinner, ThemeSwitch, ToastProvider } from "@diyneco/shared-ui";
import { QueryClient, QueryClientProvider, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState } from "react";

import { cookApi, deviceApi, whenCookSessionEnds } from "./api";
import { Board } from "./Board";
import { API_CHOICE_NEEDED, API_URL, apiReady } from "./config";
import { appVersion, cookSession, credential, DeviceRevoked, getDeviceToken } from "./device";
import { PairScreen } from "./PairScreen";
import { SignInPanel } from "./SignInPanel";
import { audioReady, buzzNewOrder, buzzReminder, saveSoundPreference, soundPreference, unlockAudio } from "./sound";
import { SoldOutPanel } from "./SoldOut";
import { TableTickets } from "./TableTickets";

type Mode = "loading" | "unpaired" | "board" | "locked" | "disabled" | "suspended";

export function KitchenApp() {
  return (
    <ApiGate ready={apiReady} needed={API_CHOICE_NEEDED}>
      <KitchenAppMain />
    </ApiGate>
  );
}

function KitchenAppMain() {
  const [client] = useState(
    () =>
      new QueryClient({
        defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false, staleTime: 5_000 } },
      }),
  );
  return (
    <QueryClientProvider client={client}>
      <ToastProvider>
        <Shell />
      </ToastProvider>
    </QueryClientProvider>
  );
}

function Shell() {
  const [mode, setMode] = useState<Mode>("loading");

  useEffect(() => {
    if (!credential.get()) {
      setMode("unpaired");
      return;
    }
    getDeviceToken()
      .then((t) => setMode(t ? "board" : "unpaired"))
      .catch((err) => setMode(err instanceof DeviceRevoked ? "unpaired" : "board"));
  }, []);

  if (mode === "loading") {
    return (
      <main className="flex min-h-dvh items-center justify-center">
        <Spinner className="size-8 text-muted" />
      </main>
    );
  }
  if (mode === "unpaired") return <PairScreen onPaired={() => setMode("board")} />;
  if (mode === "locked" || mode === "disabled" || mode === "suspended") {
    const text = {
      locked: "This display is locked by a manager.",
      disabled: "This display was turned off by a manager.",
      suspended: "Service is paused for this hotel. Please contact your manager.",
    }[mode];
    return (
      <main className="kds flex min-h-dvh flex-col items-center justify-center gap-4 p-8 text-center">
        <h1 className="font-display text-3xl font-semibold text-ink">{text}</h1>
        <p className="text-muted">The board comes back by itself once it is unlocked.</p>
        <Heartbeat onStatus={setMode} />
      </main>
    );
  }
  return <Kitchen onStatus={setMode} />;
}

/** Reports to the server every minute and applies its commands (RESET, LOCK). */
function Heartbeat({ onStatus }: { onStatus: (m: Mode) => void }) {
  useEffect(() => {
    let done: string[] = [];
    const beat = async () => {
      try {
        await getDeviceToken();
        const res = await ok(
          deviceApi.POST("/api/v1/devices/heartbeat", { body: { app_version: appVersion, completed_commands: done as never } }),
        );
        done = [];
        if (res.commands.includes("RESET")) {
          cookSession.clear();
          done.push("RESET");
        }
        onStatus(res.status === "locked" ? "locked" : res.status === "disabled" ? "disabled" : "board");
      } catch (err) {
        if (err instanceof DeviceRevoked) onStatus("unpaired");
        const code = (err as { code?: string }).code;
        if (code === "DEVICE_DISABLED") onStatus("disabled");
        if (code === "HOTEL_SUSPENDED") onStatus("suspended");
      }
    };
    void beat();
    const t = setInterval(beat, 60_000);
    return () => clearInterval(t);
  }, [onStatus]);
  return null;
}

/** How long a new order may wait unaccepted before the display reminds the kitchen again. */
const REMIND_AFTER_MS = 60_000;
const REMIND_EVERY_MS = 30_000;

function Kitchen({ onStatus }: { onStatus: (m: Mode) => void }) {
  const qc = useQueryClient();
  const [live, setLive] = useState<RealtimeStatus>("connecting");
  const [cook, setCook] = useState(() => cookSession.get());
  const [signInOpen, setSignInOpen] = useState(false);
  const [soldOutOpen, setSoldOutOpen] = useState(false);
  const pending = useRef<(() => void) | null>(null);
  const [highVis, setHighVis] = useState(false);
  const [sound, setSound] = useState(true);
  const [audioOn, setAudioOn] = useState(false);
  const [arrived, setArrived] = useState<{ room: string; number: number; count: number } | null>(null);
  const seen = useRef<Set<string> | null>(null);
  const soundRef = useRef(sound);
  soundRef.current = sound;

  useEffect(() => {
    setSound(soundPreference());
    setAudioOn(audioReady());
    // Any touch on the display unlocks sound for the rest of the shift.
    const unlock = () => void unlockAudio().then(setAudioOn);
    document.addEventListener("pointerdown", unlock);
    document.addEventListener("keydown", unlock);
    return () => {
      document.removeEventListener("pointerdown", unlock);
      document.removeEventListener("keydown", unlock);
    };
  }, []);

  useEffect(() => {
    document.documentElement.dataset.contrast = highVis ? "high" : "";
  }, [highVis]);

  useEffect(() => {
    whenCookSessionEnds(() => setCook(null));
  }, []);

  const board = useQuery({
    queryKey: ["board"],
    queryFn: async () => {
      await getDeviceToken();
      const out = await ok(deviceApi.GET("/api/v1/kitchen/orders"));
      // Times on the board are hotel time, whatever the tablet's own clock zone is.
      setDisplayLocale(out.locale, out.timezone);
      return out;
    },
    // The socket drives updates; polling covers a dropped connection (every 10 s) and is a
    // slow safety net otherwise.
    refetchInterval: live === "live" ? 60_000 : 10_000,
  });

  const tickets = useQuery({
    queryKey: ["board", "tickets"],
    queryFn: async () => {
      await getDeviceToken();
      return ok(deviceApi.GET("/api/v1/kitchen/tickets"));
    },
    refetchInterval: live === "live" ? 60_000 : 10_000,
  });
  // Something new from a table or the bar buzzes like a room order does; the first load does not.
  const seenItems = useRef<Set<string> | null>(null);
  useEffect(() => {
    const list = tickets.data?.data;
    if (!list) return;
    const ids = new Set(list.flatMap((t) => t.items.map((i) => i.id)));
    const fresh = seenItems.current !== null && [...ids].some((id) => !seenItems.current?.has(id));
    // Keep what was seen: an item that leaves the board and returns (undo) is not new.
    seenItems.current = new Set([...(seenItems.current ?? []), ...ids]);
    if (fresh && soundRef.current) buzzNewOrder();
  }, [tickets.data]);

  useEffect(() => {
    const rt = connectRealtime({
      baseUrl: API_URL,
      getToken: () => getDeviceToken(),
      // The buzzer follows the board itself (below), so orders seen by polling while the socket
      // was down buzz too, and nothing buzzes twice.
      onEvent: () => void qc.invalidateQueries({ queryKey: ["board"] }),
      onStatus: setLive,
      onFatal: (code) => onStatus(code === 4410 ? "suspended" : "unpaired"),
    });
    return () => rt.close();
  }, [qc, onStatus]);

  // A new order on the board: buzz and show who it is for. The first load only records what is
  // already there, so opening the display does not buzz for old orders.
  useEffect(() => {
    const list = board.data?.data;
    if (!list) return;
    const ids = new Set(list.map((o) => o.id));
    if (seen.current === null) {
      seen.current = ids;
      return;
    }
    const fresh = list.filter((o) => o.status === "NEW" && !seen.current?.has(o.id));
    seen.current = ids;
    if (!fresh.length) return;
    const first = fresh[0]!;
    setArrived({ room: first.room, number: first.number, count: fresh.length });
    if (soundRef.current) buzzNewOrder();
    navigator.vibrate?.([200, 100, 200]);
  }, [board.data]);

  useEffect(() => {
    if (!arrived) return;
    const t = setTimeout(() => setArrived(null), 8_000);
    return () => clearTimeout(t);
  }, [arrived]);

  // Orders nobody has accepted for a minute buzz again every 30 seconds.
  useEffect(() => {
    const t = setInterval(() => {
      const waiting = (board.data?.data ?? []).some(
        (o) => o.status === "NEW" && Date.now() - new Date(o.created_at).getTime() > REMIND_AFTER_MS,
      );
      if (waiting && soundRef.current) buzzReminder();
    }, REMIND_EVERY_MS);
    return () => clearInterval(t);
  }, [board.data]);

  const needCook = useCallback(
    (action: () => void) => {
      if (cookSession.get()) action();
      else {
        pending.current = action;
        setSignInOpen(true);
      }
    },
    [],
  );

  const signOut = async () => {
    cookSession.clear();
    setCook(null);
    await cookApi.POST("/api/v1/auth/logout").catch(() => undefined);
  };

  const orders = board.data?.data ?? [];
  return (
    <main className="kds flex h-dvh flex-col gap-4 bg-bg p-4 lg:p-6">
      <Heartbeat onStatus={onStatus} />
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <h1 className="font-display text-xl font-semibold text-ink">Kitchen</h1>
          <Badge tone={live === "live" ? "good" : live === "connecting" ? "info" : "warn"} className="text-sm">
            {live === "live" ? "Live" : live === "connecting" ? "Connecting…" : "Offline, refreshing every 10 s"}
          </Badge>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {cook ? (
            <>
              <span className="text-sm text-muted">
                Signed in: <strong className="text-ink">{cook.name}</strong>
              </span>
              <Button variant="secondary" size="lg" onClick={() => setSignInOpen(true)}>
                Switch cook
              </Button>
              <Button variant="ghost" size="lg" onClick={signOut}>
                Sign out
              </Button>
            </>
          ) : (
            <Button size="lg" onClick={() => setSignInOpen(true)}>
              Sign in with PIN
            </Button>
          )}
          <Button variant="secondary" size="lg" onClick={() => setSoldOutOpen(true)}>
            Sold out
          </Button>
          <Button
            variant="secondary"
            size="lg"
            aria-pressed={sound}
            onClick={() => {
              const next = !sound;
              setSound(next);
              saveSoundPreference(next);
              if (next) void unlockAudio().then((on) => (setAudioOn(on), on && buzzReminder()));
            }}
          >
            {sound ? "Sound on" : "Sound off"}
          </Button>
          {highVis ? null : <ThemeSwitch />}
          <Button variant="secondary" size="lg" aria-pressed={highVis} onClick={() => setHighVis(!highVis)}>
            High visibility
          </Button>
          <Button
            variant="secondary"
            size="lg"
            onClick={() => (document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen())}
          >
            Full screen
          </Button>
        </div>
      </header>
      {sound && !audioOn ? (
        <button
          type="button"
          onClick={() => void unlockAudio().then((on) => (setAudioOn(on), on && buzzReminder()))}
          className="rounded-xl bg-warn-bg px-4 py-3 text-left text-lg font-semibold text-warn"
        >
          Tap here to turn on the new-order sound
        </button>
      ) : null}
      {arrived ? (
        <div role="alert" className="animate-pulse rounded-xl bg-good px-5 py-4 font-display text-2xl font-semibold text-white">
          New order{arrived.count > 1 ? `s (${arrived.count})` : ""}: Room {arrived.room} · #{arrived.number}
        </div>
      ) : null}
      {board.error ? <ErrorNotice error={board.error} /> : null}
      {tickets.error ? <ErrorNotice error={tickets.error} /> : null}
      <TableTickets tickets={tickets.data?.data ?? []} now={Date.now()} needCook={needCook} />
      {board.isLoading ? (
        <div className="flex flex-1 items-center justify-center">
          <Spinner className="size-8 text-muted" />
        </div>
      ) : (
        <Board orders={orders} needCook={needCook} />
      )}
      <SoldOutPanel open={soldOutOpen} onClose={() => setSoldOutOpen(false)} needCook={needCook} />
      <SignInPanel
        open={signInOpen}
        onClose={() => {
          pending.current = null;
          setSignInOpen(false);
        }}
        onSignedIn={() => {
          setCook(cookSession.get());
          setSignInOpen(false);
          const action = pending.current;
          pending.current = null;
          action?.();
        }}
      />
    </main>
  );
}
