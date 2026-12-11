import { createContext, useContext, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { workspaceStorageKey } from "../api/client";

export type ThemePreference = "light" | "dark" | "system";
type Appearance = {
  preference: ThemePreference;
  dark: boolean;
  setPreference: (value: ThemePreference) => void;
};

const AppearanceContext = createContext<Appearance | null>(null);
const darkQuery = "(prefers-color-scheme: dark)";

export function InterviewAppearance({ children }: { children: ReactNode }) {
  const key = workspaceStorageKey("cp-theme");
  const [preference, update] = useState<ThemePreference>(() => {
    try {
      const stored = globalThis.localStorage?.getItem(key);
      if (stored === "light" || stored === "dark") return stored;
      const v3 = globalThis.localStorage?.getItem("ib-theme-v3");
      if (v3 === "day") return "light";
      if (v3 === "night") return "dark";
      return "system";
    } catch {
      return "system";
    }
  });
  const [systemDark, setSystemDark] = useState(() =>
    typeof window !== "undefined" && typeof window.matchMedia === "function"
      ? window.matchMedia(darkQuery).matches
      : false,
  );
  const dark = preference === "system" ? systemDark : preference === "dark";
  const [transitioning, setTransitioning] = useState(false);
  const transitionTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    return () => {
      if (transitionTimerRef.current) clearTimeout(transitionTimerRef.current);
    };
  }, []);

  useLayoutEffect(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") return;
    const query = window.matchMedia(darkQuery);
    const changed = () => setSystemDark(query.matches);
    query.addEventListener("change", changed);
    changed();
    return () => query.removeEventListener("change", changed);
  }, []);

  useLayoutEffect(() => {
    if (typeof document === "undefined" || !document.documentElement) return;
    const root = document.documentElement;
    const previous = root.dataset.theme;
    const theme = dark ? "dark" : "light";
    root.dataset.theme = theme;
    root.dataset.ibTheme = dark ? "night" : "day";
    if (root.style) {
      root.style.colorScheme = theme;
      root.style.backgroundColor = "";
    }
    return () => {
      if (previous) root.dataset.theme = previous;
      else delete root.dataset.theme;
    };
  }, [dark]);

  function setPreference(value: ThemePreference) {
    try {
      globalThis.localStorage?.setItem(key, value);
      if (value === "light" || value === "dark") {
        globalThis.localStorage?.setItem("ib-theme-v3", value === "dark" ? "night" : "day");
      }
    } catch {
      /* ignore storage errors */
    }
    if (value !== preference) {
      setTransitioning(true);
      if (transitionTimerRef.current) clearTimeout(transitionTimerRef.current);
      transitionTimerRef.current = setTimeout(() => setTransitioning(false), 240);
    }
    update(value);
  }

  return (
    <AppearanceContext.Provider value={{ preference, dark, setPreference }}>
      <div
        className="interview-app"
        data-interview-theme={dark ? "dark" : "light"}
        data-theme-transition={transitioning ? "true" : undefined}
      >
        {children}
      </div>
    </AppearanceContext.Provider>
  );
}

export function useInterviewAppearance() {
  const appearance = useContext(AppearanceContext);
  if (!appearance) throw new Error("Interview appearance requires a workspace");
  return appearance;
}

export function useOptionalInterviewAppearance() {
  return useContext(AppearanceContext);
}
