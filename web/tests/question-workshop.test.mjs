import assert from 'node:assert/strict';
import test from 'node:test';
import React from 'react';
import TestRenderer, { act } from 'react-test-renderer';

const sample = () => ({
  title: '怎样排查检索失败？',
  original_question: '原面经问题',
  skill_key: 'rag',
  question_mode: 'general',
  project_id: null,
  fact_refs: [],
  answer: {
    tldr: '先区分召回与生成失败',
    elevator: '原有概述',
    analogy: '',
    examiner: ['排查能力'],
    steps: [{ title: '对照检索结果', detail: '使用标注查询定位错误' }],
    how_to_answer: '',
    pitfalls: [],
    followups: [{ q: '如何验证？', a: '使用固定评估集' }],
    key_points: [{ title: '分层排查', detail: '先看召回结果，再看生成' }],
    terms: [],
  },
  project_answer: '',
  hypothetical_answer: '',
  missing_context: [],
  source_question_id: 42,
});

test('approval is blocked for missing project context and unfinished or empty drafts', async () => {
  const { approvalBlock } = await import('../src/lib/questionWorkshop.ts');
  const row = { status: 'DRAFT', draft_answer: '<p>answer</p>', generation_meta: { item: sample() } };
  assert.equal(approvalBlock(row), null);
  assert.match(
    approvalBlock({ ...row, generation_meta: { item: { ...sample(), question_mode: 'needs_context', missing_context: ['我的职责'] } } }),
    /资料/,
  );
  assert.match(approvalBlock({ ...row, status: 'APPROVED' }), /审核/);
  assert.match(approvalBlock({ ...row, draft_answer: '' }), /答案/);
});

test('structured draft edit persists updated answer without losing followups, criteria or source mapping', async () => {
  const { default: DraftEditor } = await import('../src/components/QuestionDraftEditor.tsx');
  let saved;
  let renderer;
  await act(async () => {
    renderer = TestRenderer.create(
      React.createElement(DraftEditor, {
        item: sample(),
        skills: [{ key: 'rag', name: 'RAG' }],
        projects: [],
        busy: false,
        onCancel() {},
        onSave: async value => {
          saved = value;
        },
      }),
    );
  });
  const field = renderer.root.findByProps({ 'aria-label': '一句话回答' });
  await act(async () => field.props.onChange({ target: { value: '新的真实回答' } }));
  const save = renderer.root.findByProps({ 'data-action': 'save-draft' });
  await act(async () => save.props.onClick());
  assert.equal(saved.answer.tldr, '新的真实回答');
  assert.deepEqual(saved.answer.followups, sample().answer.followups);
  assert.deepEqual(saved.answer.key_points, sample().answer.key_points);
  assert.equal(saved.source_question_id, 42);
  renderer.unmount();
});
