import assert from 'node:assert/strict';
import test from 'node:test';
import React from 'react';
import { act, create } from 'react-test-renderer';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { AppStateProvider } from '../src/components/AppState.tsx';
import { useSpeechRecognition } from '../src/lib/speech.ts';
import { useExamDraft } from '../src/lib/useExamDraft.ts';
import { api } from '../src/api/client.ts';

const flush = () => new Promise(resolve => setImmediate(resolve));
const storage = () => {
  const values = new Map();
  return {
    getItem: key => values.get(key) ?? null,
    setItem: (key, value) => values.set(key, value),
    removeItem: key => values.delete(key),
  };
};
let previousStorage;
test.beforeEach(() => {
  previousStorage = globalThis.sessionStorage;
  globalThis.sessionStorage = storage();
});
test.afterEach(() => {
  globalThis.sessionStorage = previousStorage;
});
async function mount(Page, path = '/') {
  let tree;
  await act(async () => {
    tree = create(
      React.createElement(
        MemoryRouter,
        { initialEntries: [path], future: { v7_startTransition: true, v7_relativeSplatPath: true } },
        React.createElement(
          AppStateProvider,
          null,
          React.createElement(Routes, null, React.createElement(Route, { path: '*', element: React.createElement(Page) })),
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
const question = {
  order_no: 1,
  short_code: 'Q-TEST',
  title: 'Explain a transaction boundary',
  qtype: 'open',
  options: null,
  skill: 'Reliability',
  answer: { text_answer: 'Original exact answer', revision: 0 },
};
const exam = {
  id: 25,
  title: 'Isolated fixture exam',
  kind: 'diagnosis',
  status: 'ACTIVE',
  duration_minutes: 30,
  questions: [question],
};

test('speech stop waits for its final transcript and ignores callbacks from a replaced recorder', async () => {
  const previousWindow = globalThis.window;
  const instances = [];
  const received = [];
  class Recognition {
    constructor() {
      instances.push(this);
    }
    start() {}
    stop() {}
    abort() {}
  }
  globalThis.window = { SpeechRecognition: Recognition };
  let speech;
  function Speech() {
    speech = useSpeechRecognition(text => received.push(text));
    return React.createElement('p', null, String(speech.listening));
  }
  const tree = await mount(Speech);
  try {
    await act(async () => speech.start());
    const first = instances[0];
    await act(async () => speech.stop());
    assert.equal(speech.listening, true, 'stop request must not unlock submission before final/onend');
    await act(async () => first.onresult({ resultIndex: 0, results: [{ isFinal: true, 0: { transcript: 'Final transcript' } }] }));
    await act(async () => first.onend());
    assert.equal(speech.listening, false);
    assert.deepEqual(received, ['Final transcript']);
    await act(async () => speech.start());
    const second = instances[1];
    await act(async () => speech.start());
    const third = instances[2];
    await act(async () => {
      second.onresult({ resultIndex: 0, results: [{ isFinal: true, 0: { transcript: 'Old recorder text' } }] });
      second.onend();
    });
    assert.equal(speech.listening, true);
    assert.deepEqual(received, ['Final transcript']);
    await act(async () => third.onend());
  } finally {
    await close(tree);
    globalThis.window = previousWindow;
  }
});

test('answer conflicts display the safe server message instead of object coercion', async () => {
  globalThis.fetch = async () =>
    Response.json(
      { detail: { code: 'ANSWER_REVISION_CONFLICT', message: 'Keep your local correction and choose a version', server_revision: 3 } },
      { status: 409 },
    );
  await assert.rejects(api.post('/exams/25/answers', {}), /Keep your local correction and choose a version/);
});

test('a slow save from the previous exam cannot block autosave in a different exam', async t => {
  t.mock.timers.enable({ apis: ['setTimeout', 'setInterval'] });
  let changeExam;
  let draft;
  let finishOld;
  const paths = [];
  globalThis.fetch = async url => {
    const p = new URL(url).pathname;
    paths.push(p);
    if (p.includes('/25/')) {
      return new Promise(resolve => {
        finishOld = () => resolve(Response.json({ ok: true, revision: 1, saved_at: 'now' }));
      });
    }
    return Response.json({ ok: true, revision: 1, saved_at: 'now' });
  };
  function Probe() {
    const [value, setValue] = React.useState(exam);
    changeExam = setValue;
    draft = useExamDraft(value, true);
    return React.createElement('p', null, draft.entries[0]?.value);
  }
  const tree = await mount(Probe);
  try {
    await act(async () => draft.edit(0, 'Old exam edit'));
    await act(async () => {
      t.mock.timers.tick(1000);
      await flush();
    });
    await act(async () => changeExam({ ...exam, id: 26 }));
    await act(async () => draft.edit(0, 'New exam edit'));
    await act(async () => {
      t.mock.timers.tick(1000);
      await flush();
    });
    assert.ok(paths.includes('/api/v1/exams/26/answers'), 'the current exam must save independently of an old request');
    await act(async () => {
      finishOld();
      await flush();
    });
    assert.equal(draft.entries[0].value, 'New exam edit');
    assert.equal(draft.entries[0].dirty, false);
  } finally {
    finishOld?.();
    await close(tree);
    t.mock.timers.reset();
  }
});
