/**
 * L3 Track-1 Deterministic DOM/CSS Visual, Typography, WCAG Contrast, Markdown Leak & CLS Audit
 * + Track-2 Dual-Theme & Component Close-Up Capture helpers.
 */
import path from 'node:path';

export async function installClsObserver(page) {
  await page.addInitScript(() => {
    window.__cpEvalCls = 0;
    try {
      const po = new PerformanceObserver((list) => {
        for (const entry of list.getEntries()) {
          if (!entry.hadRecentInput) {
            window.__cpEvalCls += entry.value || 0;
          }
        }
      });
      po.observe({ type: 'layout-shift', buffered: true });
    } catch {
      // LayoutShift observer unsupported
    }
  });
}

export async function switchThemeMode(page, mode) {
  // mode: 'light' | 'dark'
  await page.evaluate((targetMode) => {
    try {
      const root = document.documentElement;
      root.dataset.theme = targetMode;
      root.setAttribute('data-color-mode', targetMode);
      root.classList.toggle('dark', targetMode === 'dark');
      root.classList.toggle('light', targetMode === 'light');
      localStorage.setItem('cp-theme', targetMode);
      localStorage.setItem('theme', targetMode);
      localStorage.setItem('cp-appearance-theme', targetMode);
    } catch {
      // ignore storage failure
    }
  }, mode);
  await page.waitForTimeout(350);
}

export async function runVisualAndTypographyAudit(page, opts = {}) {
  const { width = 1440, checkTouchTargets = false } = opts;
  return await page.evaluate(({ vpWidth, checkTouch }) => {
    function parseRgb(colorStr) {
      if (!colorStr) return null;
      const m = colorStr.match(/rgba?\(\s*([\d.]+)[,\s]+([\d.]+)[,\s]+([\d.]+)(?:[,\s/]+([\d.]+))?\s*\)/i);
      if (!m) return null;
      return {
        r: Number(m[1]),
        g: Number(m[2]),
        b: Number(m[3]),
        a: m[4] === undefined ? 1 : Number(m[4]),
      };
    }

    function relLuminance({ r, g, b }) {
      const chan = [r, g, b].map((v) => {
        const s = v / 255;
        return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
      });
      return 0.2126 * chan[0] + 0.7152 * chan[1] + 0.0722 * chan[2];
    }

    function contrastRatio(c1, c2) {
      const l1 = relLuminance(c1);
      const l2 = relLuminance(c2);
      const hi = Math.max(l1, l2);
      const lo = Math.min(l1, l2);
      return Number(((hi + 0.05) / (lo + 0.05)).toFixed(2));
    }

    function effectiveBg(el) {
      let cur = el;
      while (cur && cur.nodeType === 1) {
        const bg = parseRgb(window.getComputedStyle(cur).backgroundColor);
        if (bg && bg.a > 0.25) return bg;
        cur = cur.parentElement;
      }
      return parseRgb(window.getComputedStyle(document.body).backgroundColor) || { r: 255, g: 255, b: 255, a: 1 };
    }

    // 1. Raw Markdown / broken diagram leak check
    const rawMarkdownLeaks = [];
    const proseNodes = Array.from(
      document.querySelectorAll('main p, main li, main td, [class*="markdown"] p, [class*="message"] p')
    ).slice(0, 120);
    for (const el of proseNodes) {
      if (el.closest('pre, code, textarea, input')) continue;
      const st = window.getComputedStyle(el);
      if (st.display === 'none' || st.visibility === 'hidden') continue;
      const txt = (el.textContent || '').trim();
      if (!txt) continue;
      if (/\*\*[^*\n]{2,60}\*\*/.test(txt) || /^#{2,4}\s+\S/.test(txt) || /```[a-z]*/i.test(txt) || /Syntax error in text/i.test(txt)) {
        rawMarkdownLeaks.push(txt.slice(0, 100));
        if (rawMarkdownLeaks.length >= 5) break;
      }
    }

    // 2. Typography rhythm (font-size, line-height ratio, heading hierarchy, desktop measure)
    const typographyWarnings = [];
    let bodyFontPx = null;
    let bodyLineHeightRatio = null;
    const sampleP = proseNodes.find((el) => (el.textContent || '').trim().length >= 24 && el.getBoundingClientRect().width > 80);
    if (sampleP) {
      const cs = window.getComputedStyle(sampleP);
      const fs = parseFloat(cs.fontSize || '14');
      const lh = cs.lineHeight === 'normal' ? fs * 1.4 : parseFloat(cs.lineHeight || String(fs * 1.5));
      bodyFontPx = Number(fs.toFixed(1));
      bodyLineHeightRatio = Number((lh / Math.max(1, fs)).toFixed(2));
      const rect = sampleP.getBoundingClientRect();
      if (fs < 13) typographyWarnings.push(`body_font_too_small:${fs}px`);
      if (bodyLineHeightRatio < 1.38) typographyWarnings.push(`line_height_cramped:${bodyLineHeightRatio}`);
      if (vpWidth >= 1200 && rect.width > 980) typographyWarnings.push(`prose_measure_too_wide:${Math.round(rect.width)}px`);
      if (vpWidth <= 420 && rect.width < 150 && (sampleP.textContent || '').trim().length > 30) {
        typographyWarnings.push(`mobile_prose_squeezed:${Math.round(rect.width)}px`);
      }
    }

    // 3. Table & Code block overflow / squeezed column check
    let tableOrCodeOverflowCount = 0;
    let squeezedTableColumns = 0;
    for (const blk of Array.from(document.querySelectorAll('main pre, main table')).slice(0, 40)) {
      const rect = blk.getBoundingClientRect();
      if (rect.width === 0 || rect.height === 0) continue;
      const parent = blk.parentElement;
      const pStyle = parent ? window.getComputedStyle(parent) : null;
      const selfStyle = window.getComputedStyle(blk);
      const scrollable = ['auto', 'scroll'].includes(selfStyle.overflowX) || (pStyle && ['auto', 'scroll'].includes(pStyle.overflowX));
      if (!scrollable && blk.scrollWidth > blk.clientWidth + 8) {
        tableOrCodeOverflowCount += 1;
      }
      if (blk.tagName === 'TABLE') {
        const ths = Array.from(blk.querySelectorAll('th'));
        for (const th of ths) {
          const w = th.getBoundingClientRect().width;
          if (w > 0 && w < 34 && (th.textContent || '').trim().length >= 2) {
            squeezedTableColumns += 1;
          }
        }
      }
    }

    // 4. Broken images / zero-height visual cards
    let brokenMediaOrCards = 0;
    for (const img of Array.from(document.querySelectorAll('main img'))) {
      if (!img.complete || img.naturalWidth === 0) brokenMediaOrCards += 1;
    }

    // 5. WCAG AA contrast sampling
    const contrastFailures = [];
    const sampleSelectors = 'main h1, main h2, main h3, main p, main button, main a, main td, main th';
    const contrastNodes = Array.from(document.querySelectorAll(sampleSelectors)).slice(0, 60);
    for (const el of contrastNodes) {
      const rect = el.getBoundingClientRect();
      if (rect.width < 10 || rect.height < 10) continue;
      const cs = window.getComputedStyle(el);
      if (cs.visibility === 'hidden' || cs.display === 'none' || Number(cs.opacity) < 0.2) continue;
      if (!(el.textContent || '').trim()) continue;
      const fg = parseRgb(cs.color);
      const bg = effectiveBg(el);
      if (!fg || !bg) continue;
      const ratio = contrastRatio(fg, bg);
      const fs = parseFloat(cs.fontSize || '14');
      const minRequired = fs >= 18 ? 3.0 : 4.5;
      if (ratio < minRequired) {
        contrastFailures.push({
          tag: el.tagName.toLowerCase(),
          text: (el.textContent || '').trim().slice(0, 32),
          ratio,
          required: minRequired,
        });
        if (contrastFailures.length >= 6) break;
      }
    }

    // 6. Mobile touch targets & awkward button wrapping
    let smallTouchTargets = 0;
    let wrappedButtons = 0;
    if (checkTouch || vpWidth <= 420) {
      for (const btn of Array.from(document.querySelectorAll('button, a[role="button"]')).slice(0, 50)) {
        const rect = btn.getBoundingClientRect();
        if (rect.width === 0 || rect.height === 0) continue;
        if (rect.height < 32 || rect.width < 32) smallTouchTargets += 1;
        if (rect.height > 64 && (btn.textContent || '').trim().length <= 14) wrappedButtons += 1;
      }
    }

    return {
      raw_markdown_leaks: rawMarkdownLeaks,
      body_font_px: bodyFontPx,
      body_line_height_ratio: bodyLineHeightRatio,
      typography_warnings: typographyWarnings,
      table_or_code_overflow_count: tableOrCodeOverflowCount,
      squeezed_table_columns: squeezedTableColumns,
      broken_media_or_cards: brokenMediaOrCards,
      contrast_failures: contrastFailures,
      small_touch_targets: smallTouchTargets,
      wrapped_buttons: wrappedButtons,
      cls_score: Number((window.__cpEvalCls || 0).toFixed(4)),
    };
  }, { vpWidth: width, checkTouch: checkTouchTargets });
}

export async function captureComponentCloseups(page, selectors, screenshotsDir, prefix) {
  const captured = {};
  if (!Array.isArray(selectors) || selectors.length === 0) return captured;
  let idx = 0;
  for (const sel of selectors.slice(0, 3)) {
    try {
      const loc = page.locator(sel).first();
      if ((await loc.count()) > 0 && (await loc.isVisible())) {
        await loc.scrollIntoViewIfNeeded().catch(() => {});
        await page.waitForTimeout(150);
        idx += 1;
        const label = `closeup_${prefix}_${idx}`;
        const outPath = path.join(screenshotsDir, `${prefix}_closeup_${idx}.png`);
        await loc.screenshot({ path: outPath });
        captured[label] = outPath;
      }
    } catch {
      // ignore non-visible or detached elements
    }
  }
  return captured;
}
