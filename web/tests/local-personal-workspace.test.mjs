import assert from 'node:assert/strict';
import test from 'node:test';
import { spawnSync } from 'node:child_process';
import { selectWorkspace } from '../src/api/client.ts';
import { subscribeImports, trackImport } from '../src/lib/importTracker.ts';

const storage = () => {
  const items = new Map();
  return { getItem: key => items.get(key) ?? null, setItem: (key, value) => items.set(key, value) };
};

test.beforeEach(t => {
  const saved = Object.fromEntries(
    ['localStorage', 'sessionStorage', 'window', 'fetch'].map(key => [
      key,
      Object.getOwnPropertyDescriptor(globalThis, key),
    ]),
  );
  Object.defineProperties(globalThis, {
    localStorage: { configurable: true, value: storage() },
    sessionStorage: { configurable: true, value: storage() },
    window: { configurable: true, value: new EventTarget() },
  });
  t.after(() => {
    for (const [key, descriptor] of Object.entries(saved)) {
      if (descriptor) Object.defineProperty(globalThis, key, descriptor);
      else delete globalThis[key];
    }
  });
});

test('workspace switches preserve the old import tracker and restore each workspace separately', () => {
  const snapshot = () => {
    let shortCodes;
    const unsubscribe = subscribeImports(items => {
      shortCodes = items.map(item => item.shortCode);
    });
    unsubscribe();
    return shortCodes;
  };
  sessionStorage.setItem(
    'cp-import-tracking-v1',
    JSON.stringify([{ id: 5, shortCode: 'original-import', startedAt: Date.now() }]),
  );
  assert.deepEqual(snapshot(), ['original-import']);
  selectWorkspace('linzhou');
  assert.deepEqual(snapshot(), []);
  trackImport(5, 'linzhou-import');
  assert.deepEqual(snapshot(), ['linzhou-import']);
  selectWorkspace('personal');
  assert.deepEqual(snapshot(), ['original-import']);
  selectWorkspace('linzhou');
  assert.deepEqual(snapshot(), ['linzhou-import']);
});

test('an open document keeps its request workspace when another tab changes the default', () => {
  const register = new URL('./register.mjs', import.meta.url).href;
  const transport = new URL('../src/api/localTransport.ts', import.meta.url).href;
  const result = spawnSync(
    process.execPath,
    [
      '--import',
      register,
      '--input-type=module',
      '--eval',
      `
    import assert from 'node:assert/strict';
    let selection = 'personal';
    globalThis.window = {};
    Object.defineProperty(globalThis, 'localStorage', { value: { getItem: () => selection, setItem: (_key, value) => { selection = value; } } });
    const { localFetch, selectLocalWorkspace } = await import(${JSON.stringify(transport)});
    selection = 'linzhou';
    globalThis.fetch = async (_url, options) => {
      assert.equal(options.headers['X-Workspace'], 'personal');
      return Response.json({});
    };
    await localFetch('/dashboard', {});
    selectLocalWorkspace('next-workspace');
    assert.equal(selection, 'next-workspace');
    await localFetch('/dashboard', {});
  `,
    ],
    { encoding: 'utf8' },
  );
  assert.equal(result.status, 0, result.stderr);
});
