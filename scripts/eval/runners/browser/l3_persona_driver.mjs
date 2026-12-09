/**
 * Optional Layer-3 Real Browser Dynamic Persona Probe (5-10 high-leverage chaotic personas).
 * Drives real `/chat` composer in Playwright (1440x900 & 390x844) across multi-turn utterances
 * while tracking streaming completion, unexpected API 4xx/5xx, console errors, CLS & screenshots.
 */
import fs from 'node:fs';
import { createRequire } from 'node:module';
import path from 'node:path';
import { installClsObserver, runVisualAndTypographyAudit } from './flows/visual_audit.mjs';

const require = createRequire(import.meta.url);

function resolvePlaywright() {
  if (process.env.STUDY_PLAYWRIGHT) return require(process.env.STUDY_PLAYWRIGHT);
  try {
    return require('playwright');
  } catch {
    const localAppData = process.env.LOCALAPPDATA || '';
    const npxRoot = path.join(localAppData, 'npm-cache', '_npx');
    if (localAppData && fs.existsSync(npxRoot)) {
      for (const entry of fs.readdirSync(npxRoot)) {
        const candidate = path.join(npxRoot, entry, 'node_modules', 'playwright');
        if (fs.existsSync(candidate)) return require(candidate);
      }
    }
    throw new Error('Playwright not found');
  }
}

function parseArgs(argv) {
  const args = {};
  for (let i = 2; i < argv.length; i += 1) {
    if (argv[i].startsWith('--')) {
      const k = argv[i].slice(2);
      const next = argv[i + 1];
      if (!next || next.startsWith('--')) args[k] = true;
      else {
        args[k] = next;
        i += 1;
      }
    }
  }
  return args;
}

export async function runBrowserPersonaProbe(opts) {
  const {
    webUrl,
    workspace = 'eval-golden',
    token = '',
    personaId = 'P-01',
    utterances = [],
    viewportWidth = 1440,
    viewportHeight = 900,
    screenshotPath = null,
  } = opts;

  const { chromium } = resolvePlaywright();
  const headless = process.env.EVAL_HEADLESS !== '0';
  let browser;
  try {
    browser = await chromium.launch({ channel: 'msedge', headless });
  } catch {
    browser = await chromium.launch({ headless });
  }

  const pageErrors = [];
  const consoleErrors = [];
  const apiErrors = [];
  const turnResults = [];

  try {
    const context = await browser.newContext({
      viewport: { width: viewportWidth, height: viewportHeight },
      ignoreHTTPSErrors: true,
    });
    const page = await context.newPage();
    page.setDefaultTimeout(35000);
    await installClsObserver(page);

    page.on('pageerror', (e) => pageErrors.push(String(e?.message || e).slice(0, 300)));
    page.on('console', (m) => {
      if (m.type() === 'error' && !m.text().includes('favicon.ico')) {
        consoleErrors.push(m.text().slice(0, 300));
      }
    });
    page.on('response', (res) => {
      if (res.status() >= 400 && res.url().includes('/api/')) {
        apiErrors.push({ method: res.request().method(), url: res.url().split('?')[0], status: res.status() });
      }
    });

    await page.addInitScript(
      ({ ws, tok }) => {
        sessionStorage.setItem('cp-login-workspace', ws);
        if (tok) sessionStorage.setItem('cp-login-token', tok);
      },
      { ws: workspace, tok: token },
    );

    await page.goto(`${webUrl.replace(/\/+$/, '')}/chat`, { waitUntil: 'domcontentloaded', timeout: 35000 });
    await page.waitForTimeout(1200);

    for (let i = 0; i < utterances.length; i += 1) {
      const text = String(utterances[i] || '').trim();
      if (!text) continue;
      const textarea = page.locator('textarea').first();
      await textarea.waitFor({ state: 'visible', timeout: 8000 });
      const beforeReplies = await page.locator('[data-testid^="msg-feedback-"]').count();
      await textarea.fill(text);
      const sendBtn = page.locator('button[type="submit"], button:has-text("发送"), button[aria-label*="发送"]').first();
      const t0 = Date.now();
      await sendBtn.click();

      let completed = false;
      const deadline = Date.now() + 28000;
      while (Date.now() < deadline) {
        const nowReplies = await page.locator('[data-testid^="msg-feedback-"]').count();
        if (nowReplies > beforeReplies) {
          completed = true;
          break;
        }
        await page.waitForTimeout(500);
      }
      turnResults.push({
        turn: i + 1,
        user_chars: text.length,
        completed,
        elapsed_ms: Date.now() - t0,
      });
    }

    const visualAudit = await runVisualAndTypographyAudit(page, {
      width: viewportWidth,
      checkTouchTargets: viewportWidth <= 420,
    });
    if (screenshotPath) {
      fs.mkdirSync(path.dirname(screenshotPath), { recursive: true });
      await page.screenshot({ path: screenshotPath, fullPage: false });
    }
    await context.close();

    return {
      ok: pageErrors.length === 0 && apiErrors.length === 0 && turnResults.every((t) => t.completed),
      synthetic: true,
      persona_id: personaId,
      viewport: `${viewportWidth}x${viewportHeight}`,
      turns: turnResults,
      visual_audit: visualAudit,
      page_errors: pageErrors,
      console_errors: consoleErrors,
      api_errors: apiErrors,
      screenshot_path: screenshotPath,
    };
  } finally {
    await browser.close();
  }
}

if (import.meta.url === `file://${process.argv[1]?.replace(/\\/g, '/')}`) {
  const args = parseArgs(process.argv);
  const utterances = args['utterances-json'] ? JSON.parse(args['utterances-json']) : [];
  runBrowserPersonaProbe({
    webUrl: args['web-url'] || 'http://127.0.0.1:5173',
    workspace: args.workspace || 'eval-golden',
    token: process.env.INTERVIEWBUDDY_OWNER_TOKEN || process.env.CAREERPILOT_OWNER_TOKEN || '',
    personaId: args['persona-id'] || 'P-01',
    utterances,
    viewportWidth: Number(args.width || 1440),
    viewportHeight: Number(args.height || 900),
    screenshotPath: args.screenshot || null,
  })
    .then((res) => process.stdout.write(`${JSON.stringify(res)}\n`))
    .catch((err) => {
      process.stdout.write(`${JSON.stringify({ ok: false, error: String(err?.message || err) })}\n`);
      process.exit(1);
    });
}
