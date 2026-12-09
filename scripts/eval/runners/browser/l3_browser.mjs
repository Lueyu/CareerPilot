import fs from 'node:fs';
import { createRequire } from 'node:module';
import path from 'node:path';
import {
  captureComponentCloseups,
  installClsObserver,
  runVisualAndTypographyAudit,
  switchThemeMode,
} from './flows/visual_audit.mjs';
import { runInteractiveFlow } from './flows/interactive_flows.mjs';

const require = createRequire(import.meta.url);

function resolvePlaywright() {
  if (process.env.STUDY_PLAYWRIGHT) {
    return require(process.env.STUDY_PLAYWRIGHT);
  }
  try {
    return require('playwright');
  } catch {
    // Fallback to Windows npm-cache _npx location used by study_browser.cjs
    const localAppData = process.env.LOCALAPPDATA || '';
    const npxRoot = path.join(localAppData, 'npm-cache', '_npx');
    if (localAppData && fs.existsSync(npxRoot)) {
      for (const entry of fs.readdirSync(npxRoot)) {
        const candidate = path.join(npxRoot, entry, 'node_modules', 'playwright');
        if (fs.existsSync(candidate)) {
          return require(candidate);
        }
      }
    }
    throw new Error('Playwright package not found. Set STUDY_PLAYWRIGHT or install playwright.');
  }
}

function parseArgs(argv) {
  const args = {};
  for (let i = 2; i < argv.length; i += 1) {
    const k = argv[i];
    if (k.startsWith('--')) {
      const key = k.slice(2);
      const next = argv[i + 1];
      if (!next || next.startsWith('--')) {
        args[key] = true;
      } else {
        args[key] = next;
        i += 1;
      }
    }
  }
  return args;
}

async function launchBrowser(chromium) {
  const headless = process.env.EVAL_HEADLESS !== '0';
  try {
    return await chromium.launch({ channel: 'msedge', headless });
  } catch {
    return await chromium.launch({ headless });
  }
}

async function inspectViewport(browser, opts) {
  const {
    webUrl,
    route,
    workspace,
    token,
    width,
    height,
    screenshotPath,
    screenshotsDir,
    scenarioId,
    vpTag,
    checkThemeToggle,
    checkModalEscape,
    flowName,
    uiAuditConfig,
  } = opts;

  const context = await browser.newContext({
    viewport: { width, height },
    ignoreHTTPSErrors: true,
  });
  const page = await context.newPage();
  page.setDefaultTimeout(35000);
  await installClsObserver(page);

  const pageErrors = [];
  const consoleErrors = [];
  const networkErrors = [];
  const apiClientErrors = [];
  const requestFailures = [];
  const allowedClientErrorMatchers = [];
  const unauthenticated = Boolean(uiAuditConfig?.unauthenticated);

  const allowClientError = (urlSubstr, statusCode = null) => {
    allowedClientErrorMatchers.push({ urlSubstr: String(urlSubstr || ''), statusCode });
  };

  if (unauthenticated) {
    // Unauthenticated boot probes legitimately return 401/403 before login
    allowClientError('/api/v1/', 401);
    allowClientError('/api/v1/', 403);
    allowClientError('/api/v1/auth/login', 400);
    allowClientError('/api/v1/auth/login', 422);
  }

  page.on('pageerror', (err) => {
    pageErrors.push(String(err?.message || err).slice(0, 400));
  });
  page.on('console', (msg) => {
    if (msg.type() === 'error') {
      const txt = msg.text();
      if (
        !txt.includes('favicon.ico') &&
        !(unauthenticated && /\b40[13]\b/.test(txt))
      ) {
        consoleErrors.push(txt.slice(0, 400));
      }
    }
  });
  page.on('response', async (res) => {
    const status = res.status();
    const urlPath = res.url().split('?')[0];
    const method = res.request().method();
    if (status >= 500) {
      let snippet = '';
      try {
        snippet = (await res.text()).slice(0, 180);
      } catch {
        // ignore body read failures
      }
      networkErrors.push({ method, url: urlPath, status, body: snippet });
    } else if (status >= 400 && status < 500 && urlPath.includes('/api/')) {
      const allowed = allowedClientErrorMatchers.some(
        (m) =>
          (!m.urlSubstr || urlPath.includes(m.urlSubstr)) &&
          (m.statusCode === null || m.statusCode === status),
      );
      if (!allowed) {
        let snippet = '';
        try {
          snippet = (await res.text()).slice(0, 180);
        } catch {
          // ignore body read failures
        }
        apiClientErrors.push({ method, url: urlPath, status, body: snippet });
      }
    }
  });
  page.on('requestfailed', (req) => {
    const url = req.url().split('?')[0];
    const errText = req.failure()?.errorText || 'failed';
    if (url.includes('/api/') && !errText.includes('ERR_ABORTED')) {
      requestFailures.push({ method: req.method(), url, error: errText.slice(0, 160) });
    }
  });

  if (!unauthenticated) {
    await page.addInitScript(
      ({ ws, tok }) => {
        try {
          sessionStorage.setItem('cp-login-workspace', ws);
          if (tok) sessionStorage.setItem('cp-login-token', tok);
          window.__cpEvalContext = { is_eval: true, workspace: ws };
        } catch {
          // ignore storage errors
        }
      },
      { ws: workspace, tok: token || '' }
    );
  } else {
    await page.addInitScript(() => {
      try {
        sessionStorage.removeItem('cp-login-workspace');
        sessionStorage.removeItem('cp-login-token');
        localStorage.removeItem('cp-login-workspace');
        localStorage.removeItem('cp-login-token');
      } catch {
        // ignore storage errors
      }
    });
  }

  const targetUrl = `${webUrl.replace(/\/+$/, '')}${route.startsWith('/') ? route : `/${route}`}`;
  try {
    await page.goto(targetUrl, { waitUntil: 'domcontentloaded', timeout: 35000 });
    await page.waitForTimeout(1500);
  } catch (err) {
    pageErrors.push(`goto_failed: ${String(err?.message || err).slice(0, 300)}`);
  }

  // Run interactive E2E / Track-2 rich-content flow before measuring & screenshotting
  const flowChecks = await runInteractiveFlow(page, flowName, {
    width,
    height,
    vpTag: vpTag || (width <= 420 ? 'mobile' : 'desktop'),
    isMobile: width <= 420,
    webUrl,
    workspace,
    uiAuditConfig,
    allowClientError,
  });

  // Optional theme toggle verification
  let themeToggled = false;
  if (checkThemeToggle) {
    try {
      const themeBtn = page.locator('button[aria-label*="主题"], button[aria-label*="Theme"], [data-testid*="theme"]').first();
      if ((await themeBtn.count()) > 0 && (await themeBtn.isVisible())) {
        await themeBtn.click();
        await page.waitForTimeout(300);
        await themeBtn.click();
        await page.waitForTimeout(200);
        themeToggled = true;
      }
    } catch {
      // non-fatal
    }
  }

  // Optional modal open-close-escape verification
  let modalEscapeOk = true;
  let modalOpened = false;
  if (checkModalEscape) {
    try {
      const trigger = page.locator('button:has-text("反馈"), button[aria-label*="反馈"]').first();
      if ((await trigger.count()) > 0 && (await trigger.isVisible())) {
        await trigger.click();
        modalOpened = true;
        await page.waitForTimeout(250);
        await page.keyboard.press('Escape');
        await page.waitForTimeout(200);
      }
    } catch {
      modalEscapeOk = false;
    }
  }

  const metrics = await page.evaluate(() => {
    const docEl = document.documentElement;
    const overflowPx = Math.max(0, Math.round(docEl.scrollWidth - window.innerWidth));
    const bodyText = (document.body?.innerText || '').trim();
    const errorBoundary =
      bodyText.includes('当前视图遇到意外错误') ||
      bodyText.includes('Something went wrong in this view');

    // Inspect primary visible interactive buttons/links for offscreen clipping or occlusion
    const ctaEls = Array.from(document.querySelectorAll('button, a[role="button"], [data-testid*="primary"]'))
      .filter((el) => {
        const style = window.getComputedStyle(el);
        const rect = el.getBoundingClientRect();
        return style.visibility !== 'hidden' && style.display !== 'none' && rect.width > 8 && rect.height > 8;
      })
      .slice(0, 20);

    let blockedCtaCount = 0;
    for (const el of ctaEls) {
      const rect = el.getBoundingClientRect();
      if (rect.right > window.innerWidth + 4 || rect.left < -4) {
        blockedCtaCount += 1;
        continue;
      }
      if (rect.top >= 0 && rect.bottom <= window.innerHeight) {
        const cx = Math.min(window.innerWidth - 1, Math.max(0, rect.left + rect.width / 2));
        const cy = Math.min(window.innerHeight - 1, Math.max(0, rect.top + rect.height / 2));
        const topEl = document.elementFromPoint(cx, cy);
        if (topEl && topEl !== el && !el.contains(topEl) && !topEl.contains(el)) {
          // Only flag if topEl belongs to a modal backdrop or sibling blocking overlay
          const topStyle = window.getComputedStyle(topEl);
          if (Number(topStyle.zIndex || 0) > 10) {
            blockedCtaCount += 1;
          }
        }
      }
    }

    const dialogs = Array.from(document.querySelectorAll('[role="dialog"], [aria-modal="true"]')).filter((d) => {
      const s = window.getComputedStyle(d);
      return s.display !== 'none' && s.visibility !== 'hidden';
    });

    return {
      overflowPx,
      errorBoundary,
      blockedCtaCount,
      openDialogCount: dialogs.length,
      textLen: bodyText.length,
      title: document.title || '',
    };
  });

  // Track-1 Deterministic DOM/CSS Typography, Contrast, Markdown Leak & CLS Audit
  const visualAudit = await runVisualAndTypographyAudit(page, {
    width,
    checkTouchTargets: Boolean(uiAuditConfig?.check_touch_targets || width <= 420),
  });

  const extraShots = {};
  if (screenshotPath) {
    fs.mkdirSync(path.dirname(screenshotPath), { recursive: true });
    await page.screenshot({ path: screenshotPath, fullPage: false });
  }

  // Track-2 Dual-Theme (Light + Dark) + Local Component Close-Up Captures
  if (screenshotsDir && uiAuditConfig) {
    if (Array.isArray(uiAuditConfig.focus_selectors) && uiAuditConfig.focus_selectors.length > 0) {
      const closeups = await captureComponentCloseups(
        page,
        uiAuditConfig.focus_selectors,
        screenshotsDir,
        `${scenarioId}_${vpTag || width}`,
      );
      Object.assign(extraShots, closeups);
    }
    if (uiAuditConfig.dual_theme) {
      for (const themeMode of ['light', 'dark']) {
        try {
          await switchThemeMode(page, themeMode);
          const themedPath = path.join(screenshotsDir, `${scenarioId}_${vpTag || width}_${themeMode}.png`);
          await page.screenshot({ path: themedPath, fullPage: false });
          extraShots[`${vpTag || width}_${themeMode}`] = themedPath;
        } catch {
          // non-fatal theme screenshot capture
        }
      }
    }
  }

  await context.close();
  const effectiveModalEscapeOk = modalEscapeOk && !(modalOpened && metrics.openDialogCount > 0);
  const frozenModalBlocking = Boolean(!effectiveModalEscapeOk || (checkModalEscape && metrics.openDialogCount > 0));

  return {
    viewport: `${width}x${height}`,
    url: targetUrl,
    horizontal_overflow_px: metrics.overflowPx,
    blocked_cta_count: metrics.blockedCtaCount,
    frozen_modal_blocking: frozenModalBlocking,
    error_boundary_hit: metrics.errorBoundary,
    text_len: metrics.textLen,
    theme_toggled: themeToggled,
    modal_escape_ok: effectiveModalEscapeOk,
    visual_audit: visualAudit,
    flow_checks: flowChecks,
    extra_screenshots: extraShots,
    page_errors: pageErrors,
    console_errors: consoleErrors,
    network_errors: networkErrors,
    api_client_errors: apiClientErrors,
    request_failures: requestFailures,
    screenshot_path: screenshotPath || null,
  };
}

async function main() {
  const args = parseArgs(process.argv);
  const webUrl = args['web-url'] || 'http://127.0.0.1:5173';
  const route = args.route || '/chat';
  const workspace = args.workspace || 'eval-golden';
  const token = process.env.INTERVIEWBUDDY_OWNER_TOKEN || process.env.CAREERPILOT_OWNER_TOKEN || '';
  const scenarioId = args['scenario-id'] || 'SC-UI';
  const shotsDir = args['screenshots-dir'] || '';
  const checkThemeToggle = Boolean(args['check-theme']);
  const checkModalEscape = Boolean(args['check-modal']);
  const flowName = args.flow || null;
  let uiAuditConfig = null;
  if (args['ui-audit-json']) {
    try {
      uiAuditConfig = JSON.parse(args['ui-audit-json']);
    } catch {
      uiAuditConfig = null;
    }
  }

  const { chromium } = resolvePlaywright();
  const browser = await launchBrowser(chromium);
  try {
    const desktopShot = shotsDir ? path.join(shotsDir, `${scenarioId}_1440.png`) : null;
    const mobileShot = shotsDir ? path.join(shotsDir, `${scenarioId}_390.png`) : null;

    const desktop = await inspectViewport(browser, {
      webUrl,
      route,
      workspace,
      token,
      width: 1440,
      height: 900,
      screenshotPath: desktopShot,
      screenshotsDir: shotsDir,
      scenarioId,
      vpTag: 'desktop',
      checkThemeToggle,
      checkModalEscape,
      flowName,
      uiAuditConfig,
    });
    const mobile = await inspectViewport(browser, {
      webUrl,
      route,
      workspace,
      token,
      width: 390,
      height: 844,
      screenshotPath: mobileShot,
      screenshotsDir: shotsDir,
      scenarioId,
      vpTag: 'mobile',
      checkThemeToggle: false,
      checkModalEscape: false,
      flowName,
      uiAuditConfig,
    });

    const allShots = {
      ...(desktopShot ? { desktop_1440: desktopShot } : {}),
      ...(mobileShot ? { mobile_390: mobileShot } : {}),
      ...(desktop.extra_screenshots || {}),
      ...(mobile.extra_screenshots || {}),
    };

    const out = {
      ok: true,
      route,
      flow: flowName,
      viewports: {
        desktop_1440: desktop,
        mobile_390: mobile,
      },
      flow_checks: [...(desktop.flow_checks || []), ...(mobile.flow_checks || [])],
      page_errors: [...desktop.page_errors, ...mobile.page_errors],
      console_errors: [...desktop.console_errors, ...mobile.console_errors],
      network_errors: [...desktop.network_errors, ...mobile.network_errors],
      api_client_errors: [...(desktop.api_client_errors || []), ...(mobile.api_client_errors || [])],
      request_failures: [...(desktop.request_failures || []), ...(mobile.request_failures || [])],
      error_boundary_hits: [
        ...(desktop.error_boundary_hit ? ['desktop_1440'] : []),
        ...(mobile.error_boundary_hit ? ['mobile_390'] : []),
      ],
      screenshot_paths: allShots,
    };
    process.stdout.write(`${JSON.stringify(out)}\n`);
  } finally {
    await browser.close();
  }
}

main().catch((err) => {
  process.stdout.write(
    `${JSON.stringify({ ok: false, error: String(err?.message || err).slice(0, 500) })}\n`
  );
  process.exit(1);
});
