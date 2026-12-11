import assert from 'node:assert/strict';
import { test } from 'node:test';
import { api, bindRegisteredNativeApi, getWorkspace } from '../src/api/client.ts';
import { createWorkspaceApi } from '../src/api/workspaceContext.ts';

test('logout invalidates a pending native response and the next account binds in the same document', async t => {
  const originalFetch = globalThis.fetch;
  const owner = createWorkspaceApi(31, () => assert.fail('unexpected invalidation'));
  const peer = createWorkspaceApi(32, () => assert.fail('unexpected invalidation'));
  const body = Promise.withResolvers();
  const staleStarted = Promise.withResolvers();
  const calls = [];
  t.after(() => {
    owner.close();
    peer.close();
    globalThis.fetch = originalFetch;
  });
  globalThis.fetch = async (path, options) => {
    const expected = options.headers.get('X-Expected-Workspace');
    calls.push([path, expected]);
    if (expected === '32') return Response.json({ workspace: 32 });
    const response = Response.json({});
    response.json = () => {
      staleStarted.resolve();
      return body.promise;
    };
    return response;
  };

  const closeOwner = bindRegisteredNativeApi({ workspaceId: 31, personalOwner: true, ...owner });
  const stale = api.get('/dashboard');
  const rejected = assert.rejects(stale, { name: 'AbortError' });
  await staleStarted.promise;
  owner.close();
  assert.equal(getWorkspace(), 'registered:unbound');
  await assert.rejects(api.get('/dashboard'), { status: 401 });

  bindRegisteredNativeApi({ workspaceId: 32, personalOwner: false, ...peer });
  closeOwner();
  assert.equal(getWorkspace(), 'registered:32');
  assert.deepEqual(await api.get('/dashboard'), { workspace: 32 });
  body.resolve({ workspace: 31 });
  await rejected;
  assert.deepEqual(calls, [
    ['/api/v1/native/dashboard', '31'],
    ['/api/v1/native/dashboard', '32'],
  ]);
});
