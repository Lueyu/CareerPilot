import assert from 'node:assert/strict';
import test from 'node:test';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { beginProjectAssessment } from '../src/lib/questionWorkshop.ts';
import { SourceCitations } from '../src/components/ProjectAnalysisPanel.tsx';

test('unreviewed project batch cannot create an assessment', async () => {
  let called = false;
  await assert.rejects(
    () =>
      beginProjectAssessment([{ id: 1, status: 'DRAFT', question_id: 37 }], 'key', {
        post: async () => {
          called = true;
        },
      }),
    /审核入库/,
  );
  assert.equal(called, false);
});

test('source citations expose frozen excerpts as escaped text and label partial excerpts', () => {
  const citation = { path: 'app/query.py', start_line: 10, end_line: 15 };
  const html = renderToStaticMarkup(
    React.createElement(SourceCitations, {
      citations: [citation],
      sourceExcerpts: [
        {
          ...citation,
          excerpt: '10: <script>globalThis.repositoryExecuted = true</script>',
          excerpt_truncated: true,
        },
      ],
    }),
  );
  assert.match(html, /app\/query\.py/);
  assert.match(html, /&lt;script&gt;/);
  assert.doesNotMatch(html, /<script>/);
  assert.match(html, /已截断|节选/);
});

test('source citations match the frozen source identity rather than a same-path older excerpt', () => {
  const citation = {
    path: 'app/query.py',
    start_line: 10,
    end_line: 15,
    source_id: 'new-source',
    source_version: 'revision-b',
  };
  const html = renderToStaticMarkup(
    React.createElement(SourceCitations, {
      citations: [citation],
      sourceExcerpts: [
        {
          ...citation,
          source_id: 'old-source',
          source_version: 'revision-a',
          excerpt: 'Old code must not replace cited evidence',
        },
        { ...citation, excerpt: 'Correct frozen evidence' },
      ],
    }),
  );
  assert.match(html, /Correct frozen evidence/);
  assert.doesNotMatch(html, /Old code must not replace cited evidence/);
});
