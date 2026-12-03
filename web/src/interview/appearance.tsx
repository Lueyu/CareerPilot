import { createContext, useContext, useLayoutEffect, useState, type ReactNode } from "react";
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
      return stored === "light" || stored === "dark" ? stored : "system";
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
    } catch {
      /* ignore storage errors */
    }
    update(value);
  }

  return (
    <AppearanceContext.Provider value={{ preference, dark, setPreference }}>
      <div className="interview-app" data-interview-theme={dark ? "dark" : "light"}>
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
