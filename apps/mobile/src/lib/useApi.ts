import { useFocusEffect } from "expo-router";
import { useCallback, useEffect, useRef, useState } from "react";
import { AppState } from "react-native";

import { call, problemText } from "./api";

/** Reads a path when the screen opens, and again every `everyMs` while it is in front. */
export function useApi<T>(path: string | null, everyMs?: number) {
  const [data, setData] = useState<T | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const latest = useRef(path);
  useEffect(() => {
    latest.current = path;
    setData(null);
    setProblem(null);
  }, [path]);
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
  useFocusEffect(
    useCallback(() => {
      void reload();
      const timer = everyMs ? setInterval(() => AppState.currentState === "active" && void reload(), everyMs) : null;
      const back = AppState.addEventListener("change", (s) => s === "active" && void reload());
      return () => {
        if (timer) clearInterval(timer);
        back.remove();
      };
    }, [reload, everyMs]),
  );
  return { data, problem, reload, setData };
}
