import { authorize, redact } from './forge-security.mjs';
import { retry } from './forge-retry.mjs';
import { IdempotencyStore } from './forge-idempotency.mjs';
const actor = { id: 'user-demo', tenantId: 'tenant-a', roles: ['editor'] };
const resource = { id: 'document-demo', tenantId: 'tenant-a' };
const store = new IdempotencyStore();
const context = { tenantId: actor.tenantId, actorId: actor.id, operationId: 'update-demo', key: 'request-demo', requestBytes: '{"title":"Demo"}' };
let writes = 0;
const operation = () => ({ saved: true, writes: ++writes });
console.log('Authorization:', authorize(actor, 'write', resource));
console.log('Cross-tenant:', authorize(actor, 'write', { ...resource, tenantId: 'tenant-b' }));
console.log('Safe metadata:', redact({ route: '/demo', apiKey: 'example-not-a-secret', nested: { email: 'demo@example.invalid' } }));
let calls = 0;
const result = await retry(() => {
  if (++calls < 2) throw new Error('synthetic temporary failure');
  return 'ok';
}, { idempotent: true, shouldRetry: () => true, baseDelayMs: 0, maxDelayMs: 0 });
console.log('Retry:', result, 'attempts:', calls);
console.log('Coalesced writes:', await Promise.all([store.run(context, operation), store.run(context, operation)]));
