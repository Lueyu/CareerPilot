/**
 * Strict L3 Playwright interaction & verification helpers.
 * Philosophy: NEVER silently pass when a button is missing, dead, or triggers an API error.
 */
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

export function record(checks, name, passed, detail = undefined) {
  const entry = { name, passed: Boolean(passed) };
  if (detail !== undefined && detail !== null && detail !== '') {
    entry.detail = String(detail).slice(0, 260);
  }
  checks.push(entry);
  return Boolean(passed);
}

export async function waitVisible(locator, timeoutMs = 7000) {
  try {
    await locator.first().waitFor({ state: 'visible', timeout: timeoutMs });
    return true;
  } catch {
    return false;
  }
}

export async function mustVisible(page, checks, selector, name, timeoutMs = 7000) {
  const loc = typeof selector === 'string' ? page.locator(selector).first() : selector.first();
  const ok = await waitVisible(loc, timeoutMs);
  return record(
    checks,
    name,
    ok,
    ok ? undefined : `Expected visible element not found: ${typeof selector === 'string' ? selector : 'locator'}`,
  );
}

export async function mustClick(page, checks, selector, name, opts = {}) {
  const {
    timeoutMs = 7000,
    expectVisible = null,
    expectHidden = null,
    expectUrlIncludes = null,
    postWaitMs = 350,
  } = opts;
  const loc = typeof selector === 'string' ? page.locator(selector).first() : selector.first();
  if (!(await waitVisible(loc, timeoutMs))) {
    return record(checks, name, false, `Button/target not visible: ${typeof selector === 'string' ? selector : 'locator'}`);
  }
  const disabled = await loc.isDisabled().catch(() => false);
  if (disabled) {
    return record(checks, name, false, `Target is disabled: ${typeof selector === 'string' ? selector : 'locator'}`);
  }
  try {
    await loc.click({ timeout: timeoutMs });
  } catch (err) {
    return record(checks, name, false, `Click failed: ${String(err?.message || err).slice(0, 200)}`);
  }
  if (postWaitMs > 0) {
    await page.waitForTimeout(postWaitMs);
  }
  if (expectVisible) {
    const vLoc = typeof expectVisible === 'string' ? page.locator(expectVisible).first() : expectVisible.first();
    const ok = await waitVisible(vLoc, timeoutMs);
    return record(checks, name, ok, ok ? undefined : `Clicked but expected element did not appear: ${expectVisible}`);
  }
  if (expectHidden) {
    try {
      const hLoc = typeof expectHidden === 'string' ? page.locator(expectHidden).first() : expectHidden.first();
      await hLoc.waitFor({ state: 'hidden', timeout: timeoutMs });
      return record(checks, name, true);
    } catch {
      return record(checks, name, false, `Clicked but expected element did not hide: ${expectHidden}`);
    }
  }
  if (expectUrlIncludes) {
    try {
      await page.waitForURL((u) => u.href.includes(expectUrlIncludes), { timeout: timeoutMs });
      return record(checks, name, true, `url=${page.url()}`);
    } catch {
      return record(checks, name, false, `Clicked but URL did not include '${expectUrlIncludes}' (got ${page.url()})`);
    }
  }
  return record(checks, name, true);
}

export async function clickAndWaitApi(page, checks, selector, name, apiMatcher, opts = {}) {
  const { method = null, timeoutMs = 15000, expectStatusMax = 299 } = opts;
  const loc = typeof selector === 'string' ? page.locator(selector).first() : selector.first();
  if (!(await waitVisible(loc, 7000))) {
    return { ok: record(checks, name, false, `Target not visible: ${selector}`), response: null };
  }
  try {
    const [res] = await Promise.all([
      page.waitForResponse(
        (r) => {
          const urlOk = typeof apiMatcher === 'string' ? r.url().includes(apiMatcher) : apiMatcher(r.url());
          const methodOk = !method || r.request().method().toUpperCase() === method.toUpperCase();
          return urlOk && methodOk;
        },
        { timeout: timeoutMs },
      ),
      loc.click({ timeout: 7000 }),
    ]);
    const status = res.status();
    const ok = status >= 200 && status <= expectStatusMax;
    record(checks, name, ok, `${res.request().method()} ${res.url().split('?')[0]} -> ${status}`);
    return { ok, response: res };
  } catch (err) {
    record(checks, name, false, `Click or API wait failed (${apiMatcher}): ${String(err?.message || err).slice(0, 180)}`);
    return { ok: false, response: null };
  }
}

export function withTempFile(filename, content) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'cp-eval-l3-'));
  const filePath = path.join(dir, filename);
  fs.writeFileSync(filePath, content, 'utf-8');
  return {
    filePath,
    cleanup() {
      try {
        fs.rmSync(dir, { recursive: true, force: true });
      } catch {
        // ignore temp cleanup error
      }
    },
  };
}

export async function ensureAssistantMessage(page, checks, kind = 'prose') {
  await page.waitForTimeout(700);
  const existingFeedback = await page.locator('[data-testid^="msg-feedback-"]').count();
  if (existingFeedback > 0 && kind === 'any') {
    record(checks, 'chat_existing_assistant_reply_found', true, `count=${existingFeedback}`);
    return true;
  }
  const textarea = page.locator('textarea').first();
  if (!(await waitVisible(textarea, 6000))) {
    record(checks, 'chat_composer_visible', false, 'Chat composer textarea not visible');
    return false;
  }
  const prompts = {
    any: '用三句话总结分布式系统中幂等性设计的要点。',
    prose: '请用二级标题、要点列表、加粗重点和一小段总结，清晰说明分布式限流中 Token Bucket 与 Sliding Window 的核心区别。',
    code_table: '请用一张 Markdown 对比表格 + 一段 15 行 Python 代码块，展示滑动窗口限流与令牌桶限流。',
    visual_cards: '请用结构化图表或卡片对比 BM25、Dense 向量检索与 Cross-Encoder 重排。',
    hitl: '请为我起草一条关于 Fencing Token 的学习笔记提案，先生成待我审批的工具提案卡片，不要直接跳过确认。',
  };
  await textarea.fill(prompts[kind] || prompts.prose);
  const sendBtn = page.locator('button[type="submit"], button:has-text("发送"), button[aria-label*="发送"]').first();
  if (!(await waitVisible(sendBtn, 5000))) {
    record(checks, 'chat_send_btn_visible', false, 'Chat submit button not visible');
    return false;
  }
  const beforeCount = await page.locator('[data-testid^="msg-feedback-"]').count();
  await sendBtn.click();
  // Wait up to 22s for an assistant reply to complete (msg-feedback bar appears on completed assistant messages)
  const deadline = Date.now() + 22000;
  let completed = false;
  while (Date.now() < deadline) {
    const nowCount = await page.locator('[data-testid^="msg-feedback-"]').count();
    if (nowCount > beforeCount) {
      completed = true;
      break;
    }
    await page.waitForTimeout(500);
  }
  record(checks, `chat_reply_completed:${kind}`, completed, completed ? 'assistant message rendered' : 'timed out waiting for completed assistant message');
  return completed;
}
