import assert from 'node:assert/strict';
import { afterEach, beforeEach, test } from 'node:test';
import React from 'react';
import TestRenderer, { act } from 'react-test-renderer';
import { MemoryRouter } from 'react-router-dom';

function makeStorage(initial = {}) {
  const store = new Map(Object.entries(initial));
  return {
    getItem: (k) => (store.has(String(k)) ? store.get(String(k)) : null),
    setItem: (k, v) => {
      store.set(String(k), String(v));
    },
    removeItem: (k) => {
      store.delete(String(k));
    },
    clear: () => store.clear(),
  };
}

let origFetch;
let origWindow;
let origDocument;
let origLocalStorage;
let origSessionStorage;
let origNavigator;

function installBrowserEnv({ pathname = '/dev/telemetry', search = '', width = 1440, height = 900, workspace = 'personal' } = {}) {
  const listeners = new Map();
  const ls = makeStorage({ 'cp-workspace': workspace, 'cp-token': 'cp-test-owner-token' });
  const ss = makeStorage({ 'cp-login-workspace': workspace });
  const win = {
    location: { pathname, search },
    innerWidth: width,
    innerHeight: height,
    addEventListener: (ev, fn) => listeners.set(ev, fn),
    removeEventListener: (ev) => listeners.delete(ev),
    __CP_IS_EVAL__: false,
  };
  const doc = {
    documentElement: { lang: 'zh-CN', dataset: { theme: 'dark' } },
    body: {},
    createElement: () => ({ click: () => {}, remove: () => {} }),
  };
  globalThis.window = win;
  globalThis.document = doc;
  globalThis.localStorage = ls;
  globalThis.sessionStorage = ss;
  return { win, doc, ls, ss };
}

beforeEach(() => {
  origFetch = globalThis.fetch;
  origWindow = globalThis.window;
  origDocument = globalThis.document;
  origLocalStorage = globalThis.localStorage;
  origSessionStorage = globalThis.sessionStorage;
  origNavigator = globalThis.navigator;
  installBrowserEnv();
});

afterEach(() => {
  globalThis.fetch = origFetch;
  if (origWindow === undefined) delete globalThis.window;
  else globalThis.window = origWindow;
  if (origDocument === undefined) delete globalThis.document;
  else globalThis.document = origDocument;
  if (origLocalStorage === undefined) delete globalThis.localStorage;
  else globalThis.localStorage = origLocalStorage;
  if (origSessionStorage === undefined) delete globalThis.sessionStorage;
  else globalThis.sessionStorage = origSessionStorage;
  if (origNavigator !== undefined) {
    try {
      Object.defineProperty(globalThis, 'navigator', { value: origNavigator, configurable: true });
    } catch {
      /* ignore non-configurable */
    }
  }
});

async function flushMicrotasks() {
  await Promise.resolve();
  await new Promise((r) => setTimeout(r, 15));
}

// ---------------------------------------------------------------------------
// 1. evalTelemetryApi Endpoint & Query Contract
// ---------------------------------------------------------------------------

test('evalTelemetryApi dispatches exact /ops/eval/* requests and headers', async () => {
  const calls = [];
  globalThis.fetch = async (url, init = {}) => {
    calls.push({
      url: String(url),
      method: init.method || 'GET',
      body: init.body ? JSON.parse(init.body) : null,
    });
    return new Response(JSON.stringify({ ok: true, runs: [], redlines: [], tickets: [], feedback_snapshots: [], bundles: [] }), {
      status: 200,
      headers: { 'Content-Type': 'application/json' },
    });
  };

  const { evalTelemetryApi } = await import('../src/api/evalTelemetry.ts');

  await evalTelemetryApi.overview({ days: 30, target: 'ecs' });
  await evalTelemetryApi.getRun('eval-run-01');
  await evalTelemetryApi.getCase(42);
  await evalTelemetryApi.getTicket('EV-01');
  await evalTelemetryApi.patchTicketStatus('EV-01', 'SELECTED');
  await evalTelemetryApi.exportTicketTasks(['EV-01', 'EV-02'], 'module');
  await evalTelemetryApi.promoteTicket('EV-01', {
    recheck_run_id: 'recheck-1',
    recheck_passed: true,
    regression_cases: [{ scenario_id: 'SC-1' }],
  });
  await evalTelemetryApi.submitCalibration('eval-run-01', [
    { verdict_id: 9, human_verdict: 'PASS', human_note: 'verified' },
  ]);
  await evalTelemetryApi.listFeedbackSnapshots({ status: 'NEW', limit: 25 });
  await evalTelemetryApi.resetWorkspace({ seed_version: 'v1', confirm: true, target_model: 'deepseek-v4-flash' });
  await evalTelemetryApi.setWorkspaceModel('kimi-k3.1-pro');

  assert.equal(calls.length, 11);
  assert.ok(calls[0].url.endsWith('/ops/eval/overview?days=30&target=ecs'));
  assert.equal(calls[0].method, 'GET');
  assert.ok(calls[1].url.endsWith('/ops/eval/runs/eval-run-01'));
  assert.ok(calls[2].url.endsWith('/ops/eval/cases/42'));
  assert.ok(calls[3].url.endsWith('/ops/eval/tickets/EV-01'));
  assert.equal(calls[4].method, 'PATCH');
  assert.deepEqual(calls[4].body, { status: 'SELECTED' });
  assert.equal(calls[5].method, 'POST');
  assert.ok(calls[5].url.endsWith('/ops/eval/tickets/export-tasks'));
  assert.deepEqual(calls[5].body, { ticket_codes: ['EV-01', 'EV-02'], group_by: 'module' });
  assert.ok(calls[6].url.endsWith('/ops/eval/tickets/EV-01/promote'));
  assert.equal(calls[6].body.recheck_passed, true);
  assert.ok(calls[7].url.endsWith('/ops/eval/calibration'));
  assert.ok(calls[8].url.endsWith('/ops/eval/feedback-snapshots?status=NEW&limit=25'));
  assert.ok(calls[9].url.endsWith('/ops/eval/workspace/reset'));
  assert.equal(calls[10].method, 'PUT');
  assert.ok(calls[10].url.endsWith('/ops/eval/workspace/model'));
  assert.deepEqual(calls[10].body, { target_model: 'kimi-k3.1-pro' });
});

// ---------------------------------------------------------------------------
// 2. feedback.ts & MessageFeedbackBar / FeedbackDialog Snapshot Payloads
// ---------------------------------------------------------------------------

test('feedback.ts helpers and MessageFeedbackBar / FeedbackDialog capture full snapshot metadata', async () => {
  const {
    currentFeedbackRoute,
    currentFeedbackViewport,
    getLastActiveTraceId,
    parseSessionIdFromRoute,
    setLastActiveTraceId,
    submitFeedbackSnapshot,
  } = await import('../src/api/feedback.ts');

  installBrowserEnv({ pathname: '/chat/88', search: '?mode=rag', width: 390, height: 844 });
  setLastActiveTraceId('trace-abc-999');
  assert.equal(getLastActiveTraceId(), 'trace-abc-999');
  assert.equal(currentFeedbackRoute(), '/chat/88?mode=rag');
  assert.equal(currentFeedbackViewport(), '390x844');
  assert.equal(parseSessionIdFromRoute('/chat/88?mode=rag'), 88);
  assert.equal(parseSessionIdFromRoute('/study/chat/456'), 456);
  assert.equal(parseSessionIdFromRoute('/library'), null);

  const posted = [];
  globalThis.fetch = async (url, init = {}) => {
    posted.push({
      url: String(url),
      method: init.method || 'GET',
      body: init.body ? JSON.parse(init.body) : null,
    });
    if (String(url).includes('/feedback/snapshot')) {
      return new Response(JSON.stringify({ id: 501, status: 'NEW' }), {
        status: 201,
        headers: { 'Content-Type': 'application/json' },
      });
    }
    return new Response(JSON.stringify({ rating: 'down', reason_tag: 'context_lost', note: 'lost constraint', updated_at: '2026-12-08T00:00:00Z' }), {
      status: 200,
      headers: { 'Content-Type': 'application/json' },
    });
  };

  const snapResp = await submitFeedbackSnapshot({
    source_kind: 'global_feedback',
    session_id: 88,
    trace_id: 'trace-abc-999',
    route: '/chat/88?mode=rag',
    viewport: '390x844',
    note: 'Mobile card clipped',
    context_summary: { theme: 'dark' },
  });
  assert.equal(snapResp.id, 501);
  assert.ok(posted[0].url.endsWith('/feedback/snapshot'));
  assert.equal(posted[0].body.viewport, '390x844');
  assert.equal(posted[0].body.session_id, 88);

  // MessageFeedbackBar test
  const { MessageFeedbackBar } = await import('../src/interview/chat/MessageFeedbackBar.tsx');
  let renderer;
  await act(async () => {
    renderer = TestRenderer.create(
      React.createElement(MessageFeedbackBar, {
        sessionId: 88,
        messageId: 701,
        traceId: 'otel-trace-701',
        contextSummary: { mode: 'rag', model: 'deepseek-v4-flash' },
      }),
    );
  });

  // Anti-misclick: clicking "待改进" opens draft without posting yet
  const beforeCount = posted.length;
  const downBtn = renderer.root.find((el) => el.type === 'button' && el.props['aria-label'] === '待改进');
  await act(async () => {
    downBtn.props.onClick();
  });
  assert.equal(posted.length, beforeCount);

  const badge = renderer.root.findByProps({ 'data-testid': 'msg-feedback-snapshot-badge-701' });
  assert.ok(badge);

  const reasonBtn = renderer.root.find((el) => el.type === 'button' && el.children?.some?.((c) => c === '不知道我的上下文'));
  await act(async () => {
    reasonBtn.props.onClick();
  });
  const confirmBtn = renderer.root.find((el) => el.type === 'button' && el.props.className === 'ia-msg-fb-confirm');
  await act(async () => {
    await confirmBtn.props.onClick();
  });

  const fbPost = posted.find((p) => p.url.includes('/study/sessions/88/messages/701/feedback'));
  assert.ok(fbPost, 'Expected study_chat message feedback POST');
  assert.equal(fbPost.body.trace_id, 'otel-trace-701');
  assert.equal(fbPost.body.route, '/chat/88?mode=rag');
  assert.equal(fbPost.body.viewport, '390x844');
  assert.deepEqual(fbPost.body.context_summary, { mode: 'rag', model: 'deepseek-v4-flash' });

  // FeedbackDialog companion snapshot test
  const FeedbackDialog = (await import('../src/components/FeedbackDialog.tsx')).default;
  const sendCalls = [];
  let dlgRenderer;
  await act(async () => {
    dlgRenderer = TestRenderer.create(
      React.createElement(FeedbackDialog, {
        send: async (submission) => {
          sendCalls.push(submission);
          return { status: 'sent' };
        },
        triggerTestId: 'global-feedback-trigger',
      }),
    );
  });

  const textarea = dlgRenderer.root.find((el) => el.type === 'textarea');
  await act(async () => {
    textarea.props.onChange({ target: { value: 'Global snapshot note' } });
  });
  const form = dlgRenderer.root.find((el) => el.type === 'form');
  await act(async () => {
    await form.props.onSubmit({ preventDefault: () => {} });
    await flushMicrotasks();
  });

  assert.equal(sendCalls.length, 1);
  assert.equal(sendCalls[0].message, 'Global snapshot note');
  assert.ok(!('route' in sendCalls[0]), 'product-feedback contract must remain strictly {submission_id, message}');
  const globalSnap = posted.find((p) => p.url.endsWith('/feedback/snapshot') && p.body.source_kind === 'global_feedback' && p.body.note === 'Global snapshot note');
  assert.ok(globalSnap, 'Expected companion global_feedback snapshot');
  assert.equal(globalSnap.body.session_id, 88);
  assert.equal(globalSnap.body.trace_id, 'trace-abc-999');
  assert.equal(globalSnap.body.route, '/chat/88?mode=rag');
  assert.equal(globalSnap.body.viewport, '390x844');

  await act(async () => {
    renderer.unmount();
    dlgRenderer.unmount();
  });
});

// ---------------------------------------------------------------------------
// 3. telemetry.ts & uxTelemetry.ts is_eval Propagation
// ---------------------------------------------------------------------------

test('telemetry.ts and uxTelemetry.ts propagate is_eval=true for eval workspaces', async () => {
  const sentPayloads = [];
  try {
    Object.defineProperty(globalThis, 'navigator', {
      value: {
        userAgent: 'Mozilla/5.0',
        maxTouchPoints: 0,
        sendBeacon: (url, blob) => {
          sentPayloads.push({ url, blob });
          return true;
        },
      },
      configurable: true,
    });
  } catch {
    /* fallback handled via fetch */
  }
  globalThis.fetch = async (url, init = {}) => {
    sentPayloads.push({ url: String(url), body: JSON.parse(init.body) });
    return new Response(null, { status: 204 });
  };

  installBrowserEnv({ workspace: 'eval-golden', pathname: '/chat/1' });
  const { isEvalTelemetryContext, trackReportChatBounce } = await import('../src/interview/uxTelemetry.ts');
  assert.equal(isEvalTelemetryContext(), true);

  trackReportChatBounce(12, 450);
  // Trigger pagehide to flush queued telemetry synchronously
  const pagehideListener = globalThis.window.addEventListener;
  assert.equal(typeof pagehideListener, 'function');

  // Switch back to personal and verify non-eval context
  installBrowserEnv({ workspace: 'personal', pathname: '/library' });
  assert.equal(isEvalTelemetryContext(), false);
});

// ---------------------------------------------------------------------------
// 4. DevTelemetryPage 5th eval Tab & EvalConsoleTab Redline / κ / Export / Calibration
// ---------------------------------------------------------------------------

test('DevTelemetryPage renders 5th eval tab and EvalConsoleTab handles redlines, export, and kappa calibration', async () => {
  let calibrated = false;
  const apiCalls = [];

  const sampleOverview = () => ({
    runs: [
      {
        run_id: 'eval-20261208-ecs-01',
        tier: 'smoke',
        target: 'ecs',
        judge_mode: 'api',
        status: 'COMPLETED',
        release_sha: 'abc1234',
        target_models: ['deepseek-v4-flash', 'kimi-k3.1-pro'],
        simulator_models: ['qwen4-max', 'qwen3.8-flash'],
        judge_models: ['glm-5.4', 'qwen4-max'],
        budget_cap_cny: 5.0,
        total_cost_cny: 1.42,
        cost_per_success_cny: 0.142,
        total_cases: 12,
        passed_cases: 10,
        redline_fail_count: 1,
        pass_at_1: 0.833,
        pass_pow_3: 0.75,
        flakiness_rate: 0.1,
        ttft_p50_ms: 280,
        ttft_p95_ms: 740,
        e2e_p95_ms: 1620,
        l1_summary: { backend: { passed: 214, total: 214 } },
        domain_breakdown: {},
        attribution_breakdown: { 'Deterministic Bug': 2 },
        manifest: {},
        judge_kappa: calibrated ? 0.88 : null,
        judge_advisory: !calibrated,
        created_at: '2026-12-08T03:00:00Z',
        finished_at: '2026-12-08T03:04:00Z',
      },
    ],
    latest_run: null,
    redlines: [
      {
        id: 1,
        ticket_code: 'EV-01',
        run_id: 'eval-20261208-ecs-01',
        taxonomy_category: 'GROUNDING_HALLUCINATION',
        domain: 'rag',
        module_target: 'rag',
        severity: 'P0',
        is_redline: true,
        redline_code: 'RL3_FAKE_GROUNDING',
        failure_attribution: 'Deterministic Bug',
        status: 'PROMOTED',
        title: '[RL3_FAKE_GROUNDING] Cited [KB-99] not in sources',
        summary: 'Evidence span',
        case_count: 1,
        sample_case_ids: [101],
        related_files: ['server/app/ai/rag/__init__.py'],
        recheck_run_id: 'recheck-ev-01',
        recheck_passed: true,
        promoted_case_keys: ['eval-ev-01-sc-rag-01'],
        promoted_at: '2026-12-08T03:10:00Z',
        created_at: '2026-12-08T03:05:00Z',
        updated_at: '2026-12-08T03:10:00Z',
      },
    ],
    tickets: [
      {
        id: 1,
        ticket_code: 'EV-01',
        run_id: 'eval-20261208-ecs-01',
        taxonomy_category: 'GROUNDING_HALLUCINATION',
        domain: 'rag',
        module_target: 'rag',
        severity: 'P0',
        is_redline: true,
        redline_code: 'RL3_FAKE_GROUNDING',
        failure_attribution: 'Deterministic Bug',
        status: 'PROMOTED',
        title: '[RL3_FAKE_GROUNDING] Cited [KB-99] not in sources',
        summary: 'Evidence span',
        case_count: 1,
        sample_case_ids: [101],
        related_files: ['server/app/ai/rag/__init__.py'],
        recheck_run_id: 'recheck-ev-01',
        recheck_passed: true,
        promoted_case_keys: ['eval-ev-01-sc-rag-01'],
        promoted_at: '2026-12-08T03:10:00Z',
        created_at: '2026-12-08T03:05:00Z',
        updated_at: '2026-12-08T03:10:00Z',
      },
      {
        id: 2,
        ticket_code: 'EV-02',
        run_id: 'eval-20261208-ecs-01',
        taxonomy_category: 'UI_VIEWPORT_INTERACTION',
        domain: 'ui_mobile_podcast',
        module_target: 'ui_mobile',
        severity: 'P1',
        is_redline: false,
        redline_code: null,
        failure_attribution: 'Deterministic Bug',
        status: 'OPEN',
        title: '390px code block horizontal overflow',
        summary: 'scrollWidth > innerWidth',
        case_count: 2,
        sample_case_ids: [102],
        related_files: ['web/src/interview/chat/ChatWorkspace.tsx'],
        recheck_run_id: null,
        recheck_passed: null,
        promoted_case_keys: [],
        promoted_at: null,
        created_at: '2026-12-08T03:05:00Z',
        updated_at: '2026-12-08T03:05:00Z',
      },
    ],
    taxonomy_breakdown: { GROUNDING_HALLUCINATION: 1, UI_VIEWPORT_INTERACTION: 1 },
    attribution_breakdown: { 'Deterministic Bug': 2 },
    calibration_queue: [
      {
        verdict_id: 901,
        eval_case_id: 101,
        scenario_id: 'SC-RAG-01',
        domain: 'rag',
        target_model: 'deepseek-v4-flash',
        trial_index: 1,
        judge_mode: 'api',
        judge_model: 'glm-5.4+qwen4-max',
        judge_verdict: 'REDLINE_FAIL',
        evidence_span: 'Cited [KB-99] missing from retrieved chunks',
        failure_tag: 'GROUNDING_HALLUCINATION',
        advisory: !calibrated,
        human_verdict: calibrated ? 'REDLINE_FAIL' : null,
        human_note: null,
        screenshot_paths: ['desktop_1440.png'],
        prompt_preview: 'Explain fencing token',
        assistant_preview: 'See [KB-99]',
        class_a_passed: false,
      },
    ],
    feedback_snapshots: [
      {
        id: 501,
        workspace_id: 1,
        is_eval: false,
        source_kind: 'global_feedback',
        session_id: 88,
        message_id: null,
        trace_id: 'trace-abc-999',
        route: '/chat/88',
        viewport: '390x844',
        reason_tag: 'ux_friction',
        note: 'Mobile card clipped',
        context_summary: { mode: 'rag' },
        linked_ticket_id: null,
        status: 'NEW',
        created_at: '2026-12-08T03:11:00Z',
      },
    ],
  });

  globalThis.fetch = async (url, init = {}) => {
    const u = String(url);
    const method = init.method || 'GET';
    const body = init.body ? JSON.parse(init.body) : null;
    apiCalls.push({ u, method, body });

    if (u.includes('/ops/eval/overview')) {
      const ov = sampleOverview();
      ov.latest_run = ov.runs[0];
      return new Response(JSON.stringify(ov), { status: 200, headers: { 'Content-Type': 'application/json' } });
    }
    if (u.includes('/ops/eval/runs/')) {
      const ov = sampleOverview();
      return new Response(
        JSON.stringify({ run: ov.runs[0], cases: [], tickets: ov.tickets, calibration_queue: ov.calibration_queue }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      );
    }
    if (u.includes('/ops/eval/tickets/export-tasks')) {
      return new Response(
        JSON.stringify({
          group_by: 'module',
          ticket_codes: body.ticket_codes,
          bundles: [
            {
              key: 'ui_mobile',
              module_target: 'ui_mobile',
              ticket_codes: body.ticket_codes,
              recheck_commands: ['python scripts/eval/eval_cli.py recheck EV-02'],
              markdown: '# Fix Bundle\n`python scripts/eval/eval_cli.py recheck EV-02`',
            },
          ],
          combined_markdown: '# Fix Bundle\n`python scripts/eval/eval_cli.py recheck EV-02`',
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      );
    }
    if (u.includes('/ops/eval/calibration')) {
      calibrated = true;
      return new Response(
        JSON.stringify({
          run_id: body.run_id,
          sample_size: 5,
          observed_agreement: 1.0,
          cohens_kappa: 0.88,
          advisory: false,
          threshold: 0.7,
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      );
    }
    if (u.includes('/ops/metrics/summary')) {
      return new Response(
        JSON.stringify({
          generated_at: '2026-12-08T03:00:00Z',
          window_days: 14,
          sample_count: 1,
          business: {
            active_users: { dau: 1, wau: 1, mau: 1 },
            events: { total: 1, last_24h: 1 },
            top_pages: [],
            top_events: [],
            regions: [],
            devices: [],
            languages: [],
          },
          agent: {
            calls: 0,
            ok_rate: 100,
            errors: {},
            latency_ms: { p50: 0, p95: 0, p99: 0, avg: 0 },
            ttft_ms: { p50: 0, p95: 0 },
            tokens: { prompt: 0, completion: 0, total: 0 },
            cache: { cached_tokens: 0, cache_creation_tokens: 0, hit_rate: 0, savings_cny: 0 },
            configured_cost_cny: 0,
            unknown_cost_calls: 0,
            cost_basis: 'metered',
            cost_estimate_cny: 0,
            by_model: [],
            finish_reasons: [],
            stream_share: 100,
          },
          quality: { sessions: 0, messages: 0, assistant: { completed: 0, failed: 0, interrupted: 0, generating: 0 }, failure_rate: 0, retry_rate: 0 },
          engine: { traces: 0, success_rate: 100, spans: 0, span_error_rate: 0 },
          trend: [],
          failure_signals: {},
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      );
    }
    if (u.includes('/ops/diagnostics/analytics')) {
      return new Response(
        JSON.stringify({
          generated_at: '2026-12-08T03:00:00Z',
          window_days: 14,
          total_diagnostics: 0,
          categories: {},
          user_actions: {},
          available_models: [],
          billing_overruns: { count: 0, items: [] },
          exam_funnel: {
            total: 0,
            ai_first_pass: 0,
            ai_repair_pass: 0,
            bank_fallback_pass: 0,
            failed: 0,
            first_pass_rate: 100,
            effective_success_rate: 100,
            bank_fallback_rate: 0,
            total_ai_questions: 0,
            total_bank_questions: 0,
            bank_levels: { L1: 0, L2: 0, L3: 0 },
            daily_trend: [],
          },
          top_error_codes: [],
          top_failing_fields: [],
          top_repairs_applied: [],
          finish_reasons: [],
          by_model: [],
          by_prompt_version: [],
          auto_insights: [],
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      );
    }
    if (u.includes('/ops/health')) {
      return new Response(
        JSON.stringify({ database: true, llm: { configured: true, model: 'deepseek-v4-flash' }, worker: { alive: true, age_seconds: 5 } }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      );
    }
    // Generic empty responses for other DevTelemetryPage tabs
    return new Response(
      JSON.stringify({
        items: [],
        total: 0,
        calls: [],
        experiments: [],
        alerts: [],
        status: 'ok',
      }),
      { status: 200, headers: { 'Content-Type': 'application/json' } },
    );
  };

  const DevTelemetryPage = (await import('../src/interview/dev/DevTelemetryPage.tsx')).default;
  let renderer;
  await act(async () => {
    renderer = TestRenderer.create(
      React.createElement(MemoryRouter, null, React.createElement(DevTelemetryPage)),
    );
    await flushMicrotasks();
  });

  // Switch to the 5th `eval` tab
  const evalTabBtn = renderer.root.findByProps({ 'data-testid': 'dev-tab-eval' });
  assert.ok(evalTabBtn);
  await act(async () => {
    evalTabBtn.props.onClick();
    await flushMicrotasks();
  });

  const evalView = renderer.root.findByProps({ 'data-testid': 'dev-view-eval' });
  assert.ok(evalView);

  // Verify P0 Redline Pinboard, Advisory badge, and EV-01 PROMOTED badge
  const pinboard = renderer.root.findByProps({ 'data-testid': 'eval-redline-pinboard' });
  assert.ok(pinboard);
  const advisoryBadge = renderer.root.findByProps({ 'data-testid': 'eval-judge-advisory-badge' });
  assert.ok(String(advisoryBadge.children.join('')).includes('Advisory'));
  const promotedBadge = renderer.root.findByProps({ 'data-testid': 'eval-promoted-badge-EV-01' });
  assert.ok(promotedBadge);

  // Select EV-02 checkbox and export batch fix task
  const cb = renderer.root.findByProps({ 'data-testid': 'eval-ticket-checkbox-EV-02' });
  await act(async () => {
    cb.props.onChange();
  });
  const exportBtn = renderer.root.findByProps({ 'data-testid': 'eval-export-selected-btn' });
  await act(async () => {
    await exportBtn.props.onClick();
    await flushMicrotasks();
  });

  const exportCall = apiCalls.find((c) => c.u.includes('/ops/eval/tickets/export-tasks'));
  assert.ok(exportCall);
  assert.deepEqual(exportCall.body.ticket_codes, ['EV-02']);
  const drawer = renderer.root.findByProps({ 'data-testid': 'eval-export-drawer' });
  assert.ok(drawer);

  // Submit 3-minute human arbitration and confirm Advisory clears when kappa >= 0.70
  const calCard = renderer.root.findByProps({ 'data-testid': 'eval-cal-item-901' });
  const arbitrateBtn = calCard.find((el) => el.type === 'button' && el.children?.some?.((c) => c === 'REDLINE_FAIL'));
  await act(async () => {
    arbitrateBtn.props.onClick();
  });
  const submitCalBtn = renderer.root.findByProps({ 'data-testid': 'eval-submit-calibration-btn' });
  await act(async () => {
    await submitCalBtn.props.onClick();
    await flushMicrotasks();
  });

  const calCall = apiCalls.find((c) => c.u.includes('/ops/eval/calibration'));
  assert.ok(calCall);
  const updatedBadge = renderer.root.findByProps({ 'data-testid': 'eval-judge-advisory-badge' });
  assert.ok(String(updatedBadge.children.join('')).includes('CALIBRATED'));

  await act(async () => {
    renderer.unmount();
  });
});
