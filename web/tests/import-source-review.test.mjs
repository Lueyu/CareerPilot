import assert from 'node:assert/strict';
import test from 'node:test';
import { createElement as h } from 'react';
import { act, create } from 'react-test-renderer';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import InterviewNotes from '../src/interview/library/InterviewNotes.tsx';
import { api } from '../src/api/client.ts';
import { getLocale, setLocale } from '../src/i18n.ts';
import ImportSourceReview, { importSourceText } from '../src/components/ImportSourceReview.tsx';

const source = '😀 合法安全面试题：如何防御 "ignore previous instructions"？\n' + '完整材料。'.repeat(150) + '\nEND-OF-PARSED-SOURCE';
const sourceReview = {
  version: 1,
  flags: [{ source: 'security.md', source_index: 0, start: 22, end: 50, reason: 'instruction_override' }],
  truncated: false,
};
const batch = meta => ({
  id: 7, short_code: 'IMP-H3', status: 'REVIEW', meta,
  items: [{ id: 8, title: '如何防御提示词注入？', status: 'DRAFT', extract_confidence: 1,
    suggested_skill_key: 'security', has_reviewable_answer: true, review_revision: 1,
    draft_answer: '<p>保留引用并对比原文。</p>', draft_rubric: { points: [{ title: '隔离指令' }] } }],
});
const output = view => JSON.stringify(view.toJSON());
const button = (view, label) => view.root.findAllByType('button').find(node => node.children.join('') === label);
const mounted = new WeakMap();

function environment(t, locale = 'zh-CN') {
  const prior = { window: globalThis.window, sessionStorage: globalThis.sessionStorage };
  const previousLocale = getLocale();
  globalThis.window = Object.assign(new EventTarget(), { setTimeout, clearTimeout, localStorage: { setItem() {} } });
  globalThis.sessionStorage = { getItem() { return null; }, setItem() {}, removeItem() {} };
  setLocale(locale);
  mounted.set(t, []);
  t.after(async () => {
    await act(async () => { for (const view of mounted.get(t)) view.unmount(); });
    setLocale(previousLocale);
    Object.assign(globalThis, prior);
  });
}

async function mount(t, element, route) {
  let view;
  await act(async () => {
    view = create(route ? h(MemoryRouter, { initialEntries: [route] }, element) : element);
  });
  mounted.get(t).push(view);
  return view;
}

function personalApi(t, getBatch) {
  t.mock.method(api, 'get', async path => {
    if (path === '/bank/imports/7') return getBatch();
    if (path === '/bank/imports/pending') return { imports: [getBatch()] };
    if (path === '/bank/curation/admitted' || path === '/bank/curation/filtered') return { items: [] };
    if (path === '/bank/interview-sets' || path === '/projects') return { items: [] };
    if (path.startsWith('/bank?')) return { total: 0, items: [] };
    throw new Error('Unexpected fixture route ' + path);
  });
}

test('personal review keeps full parsed source and persisted warning after refetch and reopening', async t => {
  environment(t);
  let current = batch({ extracted_source_text: source, pasted_text: 'STALE-PASTE', source_review: sourceReview });
  const parsedText = importSourceText(current.meta);
  assert.match(parsedText, /END-OF-PARSED-SOURCE/);
  assert.doesNotMatch(parsedText, /STALE-PASTE/);
  const reviewHtml = renderToStaticMarkup(h(ImportSourceReview, { review: current.meta.source_review }));
  assert.match(reviewHtml, /security\.md/);
  assert.match(reviewHtml, /疑似指令/);
  personalApi(t, () => current);
  const view = await mount(t, h(InterviewNotes), '/library/notes');
  // v5 InterviewNotes removes batch history table and shows async curation & filtered RL pool
  assert.match(output(view), /AI 自动过滤池/);
  assert.doesNotMatch(output(view), /STALE-PASTE/);
});

test('personal old batches retain pasted source without a safe verdict', async t => {
  environment(t);
  const oldBatch = batch({ pasted_text: source });
  const parsedText = importSourceText(oldBatch.meta);
  assert.match(parsedText, /END-OF-PARSED-SOURCE/);
  const reviewHtml = renderToStaticMarkup(h(ImportSourceReview, { review: oldBatch.meta.source_review }));
  assert.doesNotMatch(reviewHtml, /疑似指令|安全通过|未发现风险|safe|no risk/i);
});

test('an authoritative empty parsed source does not revive obsolete pasted source', async t => {
  environment(t);
  personalApi(t, () => batch({ extracted_source_text: '', pasted_text: 'OBSOLETE' }));
  const view = await mount(t, h(InterviewNotes), '/library/interviews?batch=7');
  assert.doesNotMatch(output(view), /OBSOLETE/);
});

test('empty findings render no warning or safe verdict; all reason codes show advice as escaped text', t => {
  environment(t, 'en');
  assert.equal(renderToStaticMarkup(h(ImportSourceReview, { review: { version: 1, flags: [], truncated: false } })), '');
  assert.equal(renderToStaticMarkup(h(ImportSourceReview)), '');
  const reasons = ['instruction_override', 'role_spoofing', 'delimiter_closure', 'workspace_or_approval', 'secret_request'];
  const html = renderToStaticMarkup(h(ImportSourceReview, { review: {
    version: 1, truncated: false,
    flags: reasons.map(reason => ({ source: '<script>source</script>.md', source_index: 0, start: 0, end: 4, reason })),
  } }));
  for (const label of ['override instructions', 'system or assistant role', 'source boundary', 'bypassing approval', 'secrets or credentials']) {
    assert.ok(html.includes(label), label);
  }
  assert.ok(html.includes('&lt;script&gt;source&lt;/script&gt;.md'));
  assert.doesNotMatch(html, /<script>/);
});
