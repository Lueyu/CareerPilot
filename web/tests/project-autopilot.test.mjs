import assert from 'node:assert/strict';
import test from 'node:test';
import React from 'react';
import { act, create } from 'react-test-renderer';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { AppStateProvider } from '../src/components/AppState.tsx';
import { AutopilotSettingsForm, ProjectActions } from '../src/components/ProjectAutopilot.tsx';
import ProjectMemoryCandidates from '../src/components/ProjectMemoryCandidates.tsx';
import ProjectAnalysisPanel from '../src/components/ProjectAnalysisPanel.tsx';

const flush = () => new Promise(resolve => setImmediate(resolve));
const text = tree => JSON.stringify(tree.toJSON());
const button = (tree, label) => tree.root.findAllByType('button').find(n => n.children.join('').includes(label));
async function mount(Page, path = '/', pattern = '*') {
  let tree;
  await act(async () => {
    tree = create(
      React.createElement(
        MemoryRouter,
        { initialEntries: [path], future: { v7_startTransition: true, v7_relativeSplatPath: true } },
        React.createElement(
          AppStateProvider,
          null,
          React.createElement(Routes, null, React.createElement(Route, { path: pattern, element: React.createElement(Page) })),
        ),
      ),
    );
    await flush();
  });
  return tree;
}
async function close(tree) {
  await act(async () => tree.unmount());
}
const settings = {
  enabled: true,
  consent_version: '1',
  consented_at: '2026-11-17T00:00:00Z',
  source_notice: '源码片段会发送给已配置的模型服务。',
  provider_display_name: 'Configured model',
  budget: { max_model_calls: 32, max_source_bytes: 8388608 },
  check_interval_hours: 6,
};
const queued = {
  id: 21,
  project_id: 7,
  status: 'QUEUED',
  stage: 'fetch_repo',
  coverage_status: 'PARTIAL',
  completed_modules: 0,
  total_modules: 3,
  error: null,
  allowed_actions: ['pause', 'cancel'],
};
const project = {
  id: 7,
  name: 'Real repository',
  owner: 'example',
  repo: 'repo',
  repo_url: 'https://github.com/example/repo',
  kind: 'github',
  autopilot: {
    user_status: '已导入，等待分析',
    enabled: true,
    consent_required: false,
    worker: { online: false, last_seen_at: null },
    latest_run: queued,
    latest_valid_report: null,
    pending_candidate_count: 0,
    allowed_actions: ['check_updates', 'reanalyze', 'pause', 'remove'],
  },
};
const fullReport = {
  id: 11,
  run_id: 20,
  as_of: '2026-11-16T00:00:00Z',
  source_revision: 'abc123',
  coverage_status: 'COMPLETE',
  is_latest_valid: true,
  freshness: 'CURRENT',
  report: { summary: 'Earlier valid report', architecture: [], issues: [], unknowns: [] },
  source_excerpts: [],
  active_issue_ids: [],
  issue_memories: [],
  generations: [],
};
const candidate = {
  id: 91,
  revision: 2,
  status: 'PENDING_REVIEW',
  report_id: 11,
  project_id: 7,
  base_memory_id: null,
  base_memory_revision: null,
  kind: 'architecture',
  fact_type: 'CODE_OBSERVED',
  content: 'Candidate knowledge from code',
  citations: [{ path: 'app.py', start_line: 1, end_line: 3 }],
  source_excerpts: [],
  change_reason: '新报告',
  suggested_use: '项目面试背景',
};
function fetcher({ projects = [project], run = queued, report = null, candidates = [], memories = [], onRequest, config = settings } = {}) {
  return async (url, options = {}) => {
    const p = new URL(url).pathname;
    const result = await onRequest?.(p, options);
    if (result) return result;
    if (p.endsWith('/project-autopilot/settings')) return Response.json(config);
    if (p.endsWith('/projects')) return Response.json({ items: projects });
    if (p.endsWith('/findings')) return Response.json({ items: [], stats: {} });
    if (p.endsWith('/analyses')) return Response.json({ items: [] });
    if (p.endsWith('/report')) {
      return Response.json({
        project_id: 7,
        latest_run: run,
        report,
        partial_preview: run?.coverage_status === 'PARTIAL' ? { summary: 'Saved module preview' } : null,
        worker: { online: false, last_seen_at: null },
        allowed_actions: ['check_updates', 'reanalyze'],
      });
    }
    if (p.endsWith('/memory-candidates')) return Response.json({ items: candidates });
    if (p.endsWith('/memory')) return Response.json({ items: memories });
    return Response.json({ items: [] });
  };
}

test('first enable requires source acknowledgement and preserves explicit budget when save fails', async () => {
  let saved;
  globalThis.fetch = fetcher({
    config: { ...settings, enabled: false, consented_at: null },
    onRequest: (p, o) => {
      if (o.method === 'PUT') {
        saved = JSON.parse(o.body);
        return Response.json({ detail: 'cannot save consent' }, { status: 503 });
      }
    },
  });
  const tree = await mount(AutopilotSettingsForm);
  try {
    assert.match(text(tree), /源码片段会发送/);
    assert.match(text(tree), /Configured model/);
    assert.equal(button(tree, '确认并启用自动分析').props.disabled, true);
    await act(async () => tree.root.findByProps({ 'aria-label': '确认源码发送与自动分析预算' }).props.onChange({ target: { checked: true } }));
    await act(async () => tree.root.findByProps({ 'aria-label': '自动分析模型调用预算' }).props.onChange({ target: { value: '12' } }));
    await act(async () => {
      await button(tree, '确认并启用自动分析').props.onClick();
      await flush();
    });
    assert.equal(saved.acknowledge_source_transfer, true);
    assert.equal(saved.budget.max_model_calls, 12);
    assert.match(text(tree), /cannot save consent/);
    assert.ok(button(tree, '确认并启用自动分析'));
    assert.equal(tree.root.findByProps({ 'aria-label': '自动分析模型调用预算' }).props.value, '12');
  } finally {
    await close(tree);
  }
});

test('full rerun retry reuses idempotency key and does not start a browser model request', async () => {
  const bodies = [];
  globalThis.fetch = async (url, o) => {
    bodies.push({ path: new URL(url).pathname, ...JSON.parse(o.body) });
    return Response.json({ detail: 'queue response lost' }, { status: 503 });
  };
  function Actions() {
    return React.createElement(ProjectActions, { projectId: 7, run: null, allowedActions: ['reanalyze'], onChanged: () => {} });
  }
  const tree = await mount(Actions);
  try {
    await act(async () => {
      await button(tree, '完整重新分析').props.onClick();
      await flush();
    });
    await act(async () => {
      await button(tree, '完整重新分析').props.onClick();
      await flush();
    });
    assert.equal(bodies.length, 2);
    assert.equal(bodies[0].path, '/api/v1/projects/7/reanalyze');
    assert.equal(bodies[0].mode, 'full');
    assert.ok(bodies[0].request_key);
    assert.equal(bodies[0].request_key, bodies[1].request_key);
    assert.match(text(tree), /queue response lost/);
  } finally {
    await close(tree);
  }
});

test('a newly published report does not discard an in-progress candidate correction', async () => {
  let publish;
  function Candidates() {
    const [revision, setRevision] = React.useState(11);
    publish = setRevision;
    return React.createElement(ProjectMemoryCandidates, { projectId: 7, refreshKey: revision });
  }
  globalThis.fetch = fetcher({ candidates: [candidate] });
  const tree = await mount(Candidates);
  try {
    await act(async () => button(tree, '编辑后确认').props.onClick());
    await act(async () => tree.root.findByProps({ 'aria-label': '候选记忆内容' }).props.onChange({ target: { value: 'User correction retained while source changes' } }));
    await act(async () => {
      publish(12);
      await flush();
    });
    assert.equal(tree.root.findAllByProps({ 'aria-label': '候选记忆内容' }).length, 1, 'publishing must not silently close the edit');
    assert.equal(tree.root.findByProps({ 'aria-label': '候选记忆内容' }).props.value, 'User correction retained while source changes');
  } finally {
    await close(tree);
  }
});

test('same report refreshes later candidates when the durable task completes and stops polling', async t => {
  t.mock.timers.enable({ apis: ['setTimeout', 'setInterval'] });
  let completed = false;
  let reportReads = 0;
  let candidateReads = 0;
  globalThis.fetch = fetcher({
    onRequest: p => {
      if (p.endsWith('/report')) {
        reportReads++;
        return Response.json({
          project_id: 7,
          latest_run: { ...queued, id: 11, status: completed ? 'COMPLETED' : 'RUNNING', coverage_status: 'COMPLETE' },
          report: fullReport,
          worker: { online: true },
          allowed_actions: [],
        });
      }
      if (p.endsWith('/memory-candidates')) {
        candidateReads++;
        return Response.json({ items: completed ? [candidate] : [] });
      }
    },
  });
  function Panel() {
    return React.createElement(ProjectAnalysisPanel, { projectId: 7, tab: 'improvements' });
  }
  const tree = await mount(Panel);
  try {
    assert.doesNotMatch(text(tree), /Candidate knowledge from code/);
    completed = true;
    await act(async () => {
      t.mock.timers.tick(5000);
      await flush();
    });
    assert.match(text(tree), /Candidate knowledge from code/, 'candidate publication after report publication must become visible');
    const settledReads = reportReads;
    await act(async () => {
      t.mock.timers.tick(60000);
      await flush();
    });
    assert.equal(reportReads, settledReads, 'completed tasks must not be polled indefinitely');
    assert.ok(candidateReads <= 3, 'a report poll must not create repeated candidate GET loops');
  } finally {
    await close(tree);
    t.mock.timers.reset();
  }
});

test('automatic report refresh is bounded and never overlaps an unfinished GET', async t => {
  t.mock.timers.enable({ apis: ['setTimeout', 'setInterval'] });
  let reads = 0;
  let release;
  globalThis.fetch = fetcher({
    onRequest: p => {
      if (p.endsWith('/report')) {
        reads++;
        if (reads === 2) {
          return new Promise(resolve => {
            release = () =>
              resolve(
                Response.json({
                  project_id: 7,
                  latest_run: { ...queued, status: 'RUNNING' },
                  report: null,
                  worker: { online: true },
                  allowed_actions: [],
                }),
              );
          });
        }
        return Response.json({
          project_id: 7,
          latest_run: { ...queued, status: 'RUNNING' },
          report: null,
          worker: { online: true },
          allowed_actions: [],
        });
      }
    },
  });
  function Panel() {
    return React.createElement(ProjectAnalysisPanel, { projectId: 7 });
  }
  const tree = await mount(Panel);
  try {
    await act(async () => {
      t.mock.timers.tick(5000);
      await flush();
    });
    await act(async () => {
      t.mock.timers.tick(30000);
      await flush();
    });
    assert.equal(reads, 2, 'slow GET must not accumulate concurrent report polls');
    await act(async () => {
      release();
      await flush();
    });
    for (let i = 0; i < 160; i++) {
      await act(async () => {
        t.mock.timers.tick(10000);
        await flush();
      });
    }
    const boundedReads = reads;
    for (let i = 0; i < 10; i++) {
      await act(async () => {
        t.mock.timers.tick(10000);
        await flush();
      });
    }
    assert.equal(reads, boundedReads, 'polling must stop at its finite budget');
    assert.match(text(tree), /自动刷新已暂停/);
    await act(async () => {
      await button(tree, '刷新状态').props.onClick();
      await flush();
    });
    assert.equal(reads, boundedReads + 1, 'manual refresh remains available after the polling budget');
  } finally {
    if (release) release();
    await close(tree);
    t.mock.timers.reset();
  }
});

test('valid report survives candidate budget pause or failure with an explicit incomplete-memory label', async () => {
  for (const status of ['PAUSED_BUDGET', 'BLOCKED', 'FAILED_FINAL']) {
    globalThis.fetch = fetcher({
      run: {
        ...queued,
        id: fullReport.run_id,
        report_id: fullReport.run_id,
        status,
        stage: 'extract_candidates',
        coverage_status: 'COMPLETE',
        error: { code: 'BUDGET_EXHAUSTED', message: 'Candidate stage incomplete', recoverable: status === 'PAUSED_BUDGET' },
      },
      report: fullReport,
    });
    function Panel() {
      return React.createElement(ProjectAnalysisPanel, { projectId: 7 });
    }
    const tree = await mount(Panel);
    try {
      assert.match(text(tree), /报告已生成，候选记忆尚未完成/);
      assert.match(text(tree), /Earlier valid report/);
      assert.match(text(tree), /Candidate stage incomplete/);
    } finally {
      await close(tree);
    }
  }
});

test('history opens a valid complete report despite candidate failure and blocks partial completed runs', async () => {
  let historyOpened = false;
  const fallback = fetcher({ report: fullReport });
  globalThis.fetch = async (url, o) => {
    const u = new URL(url);
    if (u.pathname.endsWith('/analyses')) {
      return Response.json({
        items: [
          { id: 10, status: 'PAUSED_BUDGET', report_status: 'VALID', coverage_status: 'COMPLETE' },
          { id: 9, status: 'COMPLETED', report_status: 'PARTIAL', coverage_status: 'PARTIAL' },
        ],
      });
    }
    if (u.searchParams.get('analysis_id') === '10') {
      historyOpened = true;
      return Response.json({
        project_id: 7,
        latest_run: queued,
        report: {
          ...fullReport,
          id: 10,
          is_latest_valid: false,
          report: { ...fullReport.report, summary: 'Complete report before candidate budget pause' },
        },
        worker: { online: true },
        allowed_actions: [],
      });
    }
    return fallback(url, o);
  };
  function Panel() {
    return React.createElement(ProjectAnalysisPanel, { projectId: 7 });
  }
  const tree = await mount(Panel);
  try {
    await act(async () => {
      await button(tree, '分析历史').props.onClick();
      await flush();
    });
    assert.equal(button(tree, '#10').props.disabled, false, 'report validity is independent of candidate task completion');
    assert.equal(button(tree, '#9').props.disabled, true, 'PARTIAL must not masquerade as complete history');
    await act(async () => {
      await button(tree, '#10').props.onClick();
      await flush();
    });
    assert.equal(historyOpened, true);
    assert.match(text(tree), /Complete report before candidate budget pause/);
  } finally {
    await close(tree);
  }
});

test('default budgets stay empty and save without total scan quotas', async () => {
  const unlimited = { max_model_calls: null, max_source_bytes: null };
  let saved;
  globalThis.fetch = fetcher({
    config: { ...settings, budget: unlimited },
    onRequest: (_p, o) => {
      if (o.method === 'PUT') {
        saved = JSON.parse(o.body);
        return Response.json({ ...settings, ...saved });
      }
    },
  });
  const tree = await mount(AutopilotSettingsForm);
  try {
    const inputs = tree.root.findAllByProps({ placeholder: '不限' });
    assert.equal(inputs.length, 2);
    assert.deepEqual(
      inputs.map(input => input.props.value),
      ['', ''],
    );
    await act(async () => {
      button(tree, '保存自动分析设置').props.onClick();
      await flush();
    });
    assert.deepEqual(saved.budget, unlimited);
  } finally {
    await close(tree);
  }
});
