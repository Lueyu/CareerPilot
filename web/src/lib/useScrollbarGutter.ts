import { useLayoutEffect, type RefObject } from "react";
import { applyScrollbarGutter } from "./scrollbarGutter";

/**
 * Keep a chat shell's `--cp-scrollbar-gutter` in sync with its scroll area's
 * real space-taking scrollbar width across resize, zoom, and content growth.
 */
export function useScrollbarGutter(
  shell: RefObject<HTMLElement>,
  area: RefObject<HTMLElement>,
): void {
  useLayoutEffect(() => {
    const shellEl = shell.current;
    const areaEl = area.current;
    if (!shellEl || !areaEl) return;

    let frame = 0;
    const measure = () => {
      applyScrollbarGutter(shellEl, areaEl);
    };
    const schedule = () => {
      if (typeof requestAnimationFrame !== "function") {
        measure();
        return;
      }
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(measure);
    };

    measure();

    const observer =
      typeof ResizeObserver === "function" ? new ResizeObserver(schedule) : undefined;
    if (observer) {
      observer.observe(areaEl);
      // Content growth can make a scrollbar appear or disappear without
      // resizing the scroll container itself.
      if (areaEl.firstElementChild) observer.observe(areaEl.firstElementChild);
    }

    const canListenResize =
      typeof window !== "undefined" && typeof window.addEventListener === "function";
    if (canListenResize) {
      window.addEventListener("resize", schedule);
    }

    return () => {
      if (typeof cancelAnimationFrame === "function") {
        cancelAnimationFrame(frame);
      }
      observer?.disconnect();
      if (canListenResize) {
        window.removeEventListener("resize", schedule);
      }
      shellEl.style.removeProperty("--cp-scrollbar-gutter");
    };
  }, [shell, area]);
}
