import test from 'node:test';
import assert from 'node:assert/strict';
import { authorize, redact } from './forge-security.mjs';
import { retry } from './forge-retry.mjs';
import { IdempotencyStore, IdempotencyConflict, CapacityExceeded } from './forge-idempotency.mjs';

const actor = roles => ({ id: 'a', tenantId: 'one', roles });
const resource = { id: 'r', tenantId: 'one' };
const ctx = { tenantId: 'one', actorId: 'a', operationId: 'create', key: 'k', requestBytes: '{"x":1}' };
test('viewer read only', () => {
  assert.equal(authorize(actor(['viewer']), 'read', resource).allowed, true);
  assert.equal(authorize(actor(['viewer']), 'write', resource).allowed, false);
});
test('editor cannot delete; admin can', () => {
  assert.equal(authorize(actor(['editor']), 'delete', resource).allowed, false);
  assert.equal(authorize(actor(['admin']), 'delete', resource).allowed, true);
});
test('admin cannot cross tenant boundaries', () => {
  assert.deepEqual(authorize(actor(['admin']), 'read', { ...resource, tenantId: 'two' }), { allowed: false, reason: 'tenant-mismatch' });
});
test('malformed principals, actions and inherited role names fail closed', () => {
  for (const roles of [[], ['__proto__'], ['constructor'], [null], ['admin', 'unknown'], new Array(1)]) {
    assert.equal(authorize(actor(roles), 'read', resource).allowed, false);
  }
  assert.equal(authorize(null, 'read', resource).allowed, false);
  assert.equal(authorize(actor(['admin']), 'toString', resource).allowed, false);
  assert.equal(authorize(actor(['admin']), 'read', { id: 'r', tenantId: ' ' }).allowed, false);
});
test('redaction handles nested fields and normalized key names without mutation', () => {
  const payload = { Authorization: 'demo', nested: [{ 'refresh_token': 'demo', email: 'demo@example.invalid', ok: 1 }], route: '/demo' };
  const before = structuredClone(payload);
  const result = redact(payload);
  assert.equal(result.Authorization, '[REDACTED]');
  assert.equal(result.nested[0].refresh_token, '[REDACTED]');
  assert.equal(result.nested[0].email, '[REDACTED]');
  assert.equal(result.nested[0].ok, 1);
  assert.deepEqual(payload, before);
});
test('redaction avoids accessors and cycles', () => {
  let called = false;
  const input = { route: '/test', get trap() { called = true; return 'hidden'; } };
  input.self = input;
  const result = redact(input);
  assert.equal(result.self, '[CIRCULAR]');
  assert.equal(result.trap, '[OMITTED]');
  assert.equal(called, false);
});
test('redaction limits traversal; rejects prototype pollution', () => {
  const input = JSON.parse('{"__proto__":{"polluted":true},"deep":{"one":{"two":1}}}');
  const output = redact(input, { maxDepth: 2 });
  assert.equal(Object.getPrototypeOf(output), null);
  assert.equal({}.polluted, undefined);
  assert.equal(output.deep.one, '[TRUNCATED]');
  assert.equal(redact([1, 2, 3], { maxItems: 2 })[1], '[TRUNCATED]');
});
test('retry rejects implied non-idempotent retries', async () => {
  await assert.rejects(retry(() => 1), /idempotency/);
});
test('retry recovers and honors capped jitter', async () => {
  let calls = 0; const delays = [];
  const result = await retry(() => { if (++calls < 3) throw new Error('temporary'); return 42; }, {
    idempotent: true, attempts: 5, baseDelayMs: 100, maxDelayMs: 150,
    random: () => 0.5, shouldRetry: () => true, sleep: async ms => { delays.push(ms); },
  });
  assert.equal(result, 42);
  assert.deepEqual(delays, [50, 75]);
});
test('retry refuses unclassified failure and stops at attempt limit', async () => {
  let calls = 0;
  const operation = () => { calls++; throw new Error('oops'); };
  await assert.rejects(retry(operation, { idempotent: true }), /oops/);
  assert.equal(calls, 1);
  await assert.rejects(retry(operation, { idempotent: true, attempts: 2, shouldRetry: () => true, sleep: async () => {} }), /oops/);
  assert.equal(calls, 3);
});
test('abort stops further attempts', async () => {
  const controller = new AbortController();
  let calls = 0;
  await assert.rejects(retry(() => { calls++; throw Error('temporary'); }, {
    idempotent: true, signal: controller.signal, shouldRetry: () => true,
    sleep: async () => { controller.abort(); }
  }), { name: 'AbortError' });
  assert.equal(calls, 1);
});
test('single attempt supports non-idempotent operation', async () => {
  assert.equal(await retry(() => 'done', { attempts: 1 }), 'done');
});
test('concurrent identical scoped requests coalesce and clone output', async () => {
  const store = new IdempotencyStore(); let calls = 0;
  const operation = async () => ({ calls: ++calls });
  const [a, b] = await Promise.all([store.run(ctx, operation), store.run(ctx, operation)]);
  assert.equal(calls, 1); a.calls = 99;
  assert.equal(b.calls, 1);
  assert.equal((await store.run(ctx, operation)).calls, 1);
});
test('same key with different bytes fails; scopes do not cross tenants or actors', async () => {
  const store = new IdempotencyStore();
  await store.run(ctx, () => 'one');
  await assert.rejects(store.run({ ...ctx, requestBytes: 'different' }, () => 2), IdempotencyConflict);
  assert.equal(await store.run({ ...ctx, tenantId: 'two' }, () => 'two'), 'two');
  assert.equal(await store.run({ ...ctx, actorId: 'different' }, () => 'different'), 'different');
  assert.equal(await store.run({ ...ctx, operationId: 'other' }, () => 'other'), 'other');
});
test('failed requests clear reservation; expiry allows fresh request', async () => {
  let now = 0;
  const store = new IdempotencyStore({ ttlMs: 10, clock: () => now });
  await assert.rejects(store.run(ctx, () => { throw Error('fail'); }), /fail/);
  assert.equal(await store.run(ctx, () => 'first'), 'first');
  now = 9; assert.equal(await store.run(ctx, () => 'second'), 'first');
  now = 10; assert.equal(await store.run(ctx, () => 'second'), 'second');
});
test('capacity rejects a new reservation without evicting active work', async () => {
  const store = new IdempotencyStore({ maxEntries: 1 });
  let finish;
  const work = store.run(ctx, () => new Promise(resolve => { finish = resolve; }));
  await assert.rejects(store.run({ ...ctx, key: 'second' }, () => 2), CapacityExceeded);
  finish('ok');
  assert.equal(await work, 'ok');
});
