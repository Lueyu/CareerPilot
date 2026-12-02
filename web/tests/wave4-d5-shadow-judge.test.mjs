import assert from 'node:assert/strict';
import test from 'node:test';
import React from 'react';
import { act, create } from 'react-test-renderer';
import { MemoryRouter } from 'react-router-dom';
import DiagnosisReport from '../src/pages/DiagnosisReport.tsx';
import ShadowJudgePanel from '../src/components/ShadowJudgePanel.tsx';

const h = React.createElement;
const flush = () => new Promise((resolve) => setImmediate(resolve));

function setupStorage() {
  const values = new Map();
  const storage = {
    getItem: (k) => values.get(k) ?? null,
    setItem: (k, v) => values.set(k, String(v)),
    removeItem: (k) => values.delete(k),
  };
  const descriptors = Object.fromEntries(
    ['localStorage', 'sessionStorage'].map((name) => [
      name,
      Object.getOwnPropertyDescriptor(globalThis, name),
    ]),
  );
  for (const name of Object.keys(descriptors)) {
    Object.defineProperty(globalThis, name, { configurable: true, value: storage });
  }
  return () => {
    for (const [name, descriptor] of Object.entries(descriptors)) {
      if (descriptor) Object.defineProperty(globalThis, name, descriptor);
      else delete globalThis[name];
    }
  };
}

const sampleReview = {
  review_id: 'shadow-abc1234567',
  mode: 'READ_ONLY_SHADOW',
  official_unchanged: true,
  exam_id: 77,
  exam_title: 'D5 Shadow Fixture',
  exam_status: 'COMPLETED',
  official_exam_score: 72.0,
  created_at: '2026-12-03T03:00:00Z',
  route: 'study_strong',
  provider: 'deepseek',
  model: 'deepseek-reasoner',
  judge_version: 'judge-v2',
  config_changed_detected: true,
  non_official_source: false,
  trace_id: 901,
  metrics: {
    question_count: 2,
    compared_count: 2,
    official_total_points: 14.0,
    shadow_total_points: 15.0,
    max_total_points: 20.0,
    official_score_100: 70.0,
    shadow_score_100: 75.0,
    mean_abs_error: 0.5,
    max_abs_error: 1.0,
    verdict_agreement_rate: 0.5,
    within_1pt_rate: 1.0,
  },
  questions: [
    {
      order_no: 1,
      exam_question_id: 11,
      short_code: 'Q-01',
      title: 'Durable Outbox Recovery',
      qtype: 'open',
      max_points: 10,
      official_points: 7,
      shadow_points: 8,
      delta_points: 1,
      official_verdict: 'PARTIAL',
      shadow_verdict: 'CORRECT',
      reasoning: 'Covered transactional outbox before lease renewal.',
    },
    {
      order_no: 2,
      exam_question_id: 12,
      short_code: 'Q-02',
      title: 'Prefix KV Cache Alignment',
      qtype: 'open',
      max_points: 10,
      official_points: 7,
      shadow_points: 7,
      delta_points: 0,
      official_verdict: 'CORRECT',
      shadow_verdict: 'CORRECT',
      reasoning: 'Matches canonical prefix stability criteria.',
    },
  ],
};

test('ShadowJudgePanel executes read-only shadow review on demand and displays diff table', async (t) => {
  t.after(setupStorage());
  const calls = [];
  t.mock.method(globalThis, 'fetch', async (url, options = {}) => {
    calls.push({ url: String(url), method: options.method || 'GET', body: options.body || null });
    if (String(url).endsWith('/exams/77/shadow-review') && options.method === 'POST') {
      return Response.json(sampleReview);
    }
    if (String(url).endsWith('/exams/77/shadow-reviews')) {
      return Response.json({
        exam_id: 77,
        official_score: 72.0,
        official_status: 'COMPLETED',
        official_unchanged: true,
        reviews: [sampleReview],
      });
    }
    throw new Error(`Unexpected URL: ${url}`);
  });

  let tree;
  t.after(() => act(async () => tree?.unmount()));
  await act(async () => {
    tree = create(h(ShadowJudgePanel, { examId: 77 }));
    await flush();
  });

  // Zero eager fetch calls on initial mount (preserves existing DiagnosisReport test contracts)
  assert.equal(calls.length, 0);

  const select = tree.root.findByType('select');
  await act(async () => {
    select.props.onChange({ target: { value: 'study_strong' } });
  });

  const runBtn = tree.root
    .findAllByType('button')
    .find((btn) => btn.children.join('').includes('发起只读影子复评'));
  assert.ok(runBtn);

  await act(async () => {
    await runBtn.props.onClick();
    await flush();
  });

  assert.equal(calls.length, 1);
  assert.ok(calls[0].url.endsWith('/exams/77/shadow-review'));
  assert.equal(calls[0].method, 'POST');
  assert.equal(JSON.parse(calls[0].body).route, 'study_strong');
  assert.equal(JSON.parse(calls[0].body).use_cache, false);

  const output = JSON.stringify(tree.toJSON());
  assert.match(output, /Durable Outbox Recovery/);
  assert.match(output, /0\.5 pts/);
  assert.match(output, /50%/);
  assert.match(output, /100%/);
  assert.match(output, /\+1/);
  assert.match(output, /只读隔离|READ-ONLY/);
  // Config changed warning is localized user copy, never raw CONFIG_CHANGED code
  assert.ok(tree.root.findByProps({ 'data-testid': 'shadow-config-notice' }));
  assert.doesNotMatch(output, /CONFIG_CHANGED|NON_OFFICIAL_PUBLICATION/);
});

test('DiagnosisReport mounts ShadowJudgePanel without firing extra requests on initial load', async (t) => {
  t.after(setupStorage());
  const requestedUrls = [];
  t.mock.method(globalThis, 'fetch', async (url) => {
    requestedUrls.push(String(url));
    return Response.json({
      id: 77,
      title: 'Diagnosis with D5 panel',
      status: 'COMPLETED',
      score: 72,
      total_points: 10,
      gained_points: 7.2,
      questions: [
        {
          order_no: 1,
          short_code: 'Q-01',
          title: 'Durable Outbox Recovery',
          qtype: 'open',
          answer: { points: 7.2, max_points: 10, verdict: 'PARTIAL', feedback: {} },
        },
      ],
    });
  });

  let tree;
  t.after(() => act(async () => tree?.unmount()));
  await act(async () => {
    tree = create(
      h(
        MemoryRouter,
        {
          initialEntries: ['/exam/diagnosis/report?id=77'],
          future: { v7_startTransition: true, v7_relativeSplatPath: true },
        },
        h(DiagnosisReport),
      ),
    );
    await flush();
  });

  assert.deepEqual(
    requestedUrls.filter((u) => !u.endsWith('/exams/77/report')),
    [],
  );
  assert.ok(tree.root.findByProps({ 'data-testid': 'shadow-judge-panel' }));
});
