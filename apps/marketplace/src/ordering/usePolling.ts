"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { call, problemText } from "../client";

/** Reads a path now and every few seconds while the page is in view, so the phone follows the
 * room tablet and the waiter. */
export function usePolling<T>(path: string | null, everyMs = 10_000) {
  const [data, setData] = useState<T | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const latest = useRef(path);
  latest.current = path;
  const reload = useCallback(async () => {
    if (!path) return;
    try {
      const got = await call<T>("GET", path);
      if (latest.current !== path) return;
      setData(got);
      setProblem(null);
    } catch (e) {
      if (latest.current === path) setProblem(problemText(e));
    }
  }, [path]);
  useEffect(() => {
    setData(null);
    void reload();
    const tick = () => document.visibilityState === "visible" && void reload();
    const timer = setInterval(tick, everyMs);
    document.addEventListener("visibilitychange", tick);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", tick);
    };
  }, [reload, everyMs]);
  return { data, problem, reload, setData };
}
