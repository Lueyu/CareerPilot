import { useEffect, useState } from "react";

export const MOBILE_VIEWPORT_QUERY = "(max-width: 768px)";

function matchesMobileViewport(): boolean {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
    return false;
  }
  return Boolean(window.matchMedia(MOBILE_VIEWPORT_QUERY).matches);
}

/**
 * Reactive viewport hook matching InterviewBuddy's canonical <=768px mobile breakpoint.
 * Safely defaults to false in SSR and desktop unit-test harnesses.
 */
export function useIsMobile(): boolean {
  const [mobile, setMobile] = useState<boolean>(matchesMobileViewport);

  useEffect(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
      return;
    }
    const mq = window.matchMedia(MOBILE_VIEWPORT_QUERY);
    setMobile(Boolean(mq.matches));
    const onChange = (event?: MediaQueryListEvent) => {
      setMobile(Boolean(event ? event.matches : mq.matches));
    };
    mq.addEventListener?.("change", onChange);
    return () => mq.removeEventListener?.("change", onChange);
  }, []);

  return mobile;
}

function isEditableTarget(target: EventTarget | null): boolean {
  if (!target || typeof target !== "object") return false;
  const el = target as { tagName?: string; type?: string; isContentEditable?: boolean };
  if (el.isContentEditable) return true;
  const tag = (el.tagName || "").toUpperCase();
  if (tag === "TEXTAREA") return true;
  if (tag === "INPUT") {
    const kind = (el.type || "text").toLowerCase();
    return !["checkbox", "radio", "range", "button", "submit", "reset", "file", "hidden", "color"].includes(kind);
  }
  return false;
}

/**
 * Detects soft-keyboard presence on mobile via visualViewport delta and text-field focus,
 * syncing `data-cp-mobile-keyboard="open"` on documentElement so fixed bottom bars
 * (4-Tab Bar and 56px Mini Podcast Bar) cleanly yield vertical space.
 */
export function useMobileKeyboardOpen(enabled: boolean): boolean {
  const [keyboardOpen, setKeyboardOpen] = useState(false);

  useEffect(() => {
    if (typeof document === "undefined" || !document.documentElement) return;
    if (!enabled) {
      setKeyboardOpen(false);
      delete document.documentElement.dataset.cpMobileKeyboard;
      return;
    }

    let focusedEditable = isEditableTarget(document.activeElement);
    let baselineHeight =
      typeof window !== "undefined" && typeof window.innerHeight === "number"
        ? window.innerHeight
        : 0;

    const recompute = () => {
      const vv = typeof window !== "undefined" ? window.visualViewport : undefined;
      let viewportShrunk = false;
      if (vv && typeof vv.height === "number" && baselineHeight > 0) {
        if (vv.height > baselineHeight) baselineHeight = vv.height;
        viewportShrunk = baselineHeight - vv.height > 130;
      }
      const next = viewportShrunk || focusedEditable;
      setKeyboardOpen(next);
      if (next) {
        document.documentElement.dataset.cpMobileKeyboard = "open";
      } else {
        delete document.documentElement.dataset.cpMobileKeyboard;
      }
    };

    const onFocusIn = (event: Event) => {
      focusedEditable = isEditableTarget(event.target);
      recompute();
    };
    const onFocusOut = () => {
      window.setTimeout(() => {
        focusedEditable = isEditableTarget(document.activeElement);
        recompute();
      }, 60);
    };

    recompute();
    document.addEventListener?.("focusin", onFocusIn);
    document.addEventListener?.("focusout", onFocusOut);
    window.visualViewport?.addEventListener?.("resize", recompute);

    return () => {
      document.removeEventListener?.("focusin", onFocusIn);
      document.removeEventListener?.("focusout", onFocusOut);
      window.visualViewport?.removeEventListener?.("resize", recompute);
      delete document.documentElement.dataset.cpMobileKeyboard;
    };
  }, [enabled]);

  return keyboardOpen;
}
