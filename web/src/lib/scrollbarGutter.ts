/**
 * Measure the scroll container's real space-taking vertical scrollbar gutter
 * and publish it on the parent shell as `--cp-scrollbar-gutter`.
 *
 * Overlay scrollbars measure 0 and shift nothing. Measuring the actual scroll
 * container avoids hard-coding a constant that varies across OS, browser, and
 * zoom level.
 */
export function applyScrollbarGutter(
  shellEl: HTMLElement | null,
  areaEl: HTMLElement | null,
): number {
  if (!shellEl || !areaEl) return 0;
  const gutter = Math.max(0, areaEl.offsetWidth - areaEl.clientWidth);
  const next = `${gutter}px`;
  if (shellEl.style.getPropertyValue?.("--cp-scrollbar-gutter") !== next) {
    shellEl.style.setProperty("--cp-scrollbar-gutter", next);
  }
  return gutter;
}
