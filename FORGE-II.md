# Forge II — implementation patterns

## Hybrid retrieval

```mermaid
flowchart LR
  Corpus["Synthetic corpus"] --> Lex["BM25"]
  Corpus --> Embed["Local vector index"]
  Query --> Lex
  Query --> Embed
  Lex --> RRF["Reciprocal rank fusion"]
  Embed --> RRF
  RRF --> Gate{"Candidate evidence?"}
  Gate -->|No| Abstain["Abstain"]
  Gate -->|Yes| Source["Passage IDs + source text"]
  Source --> Extract["Exact excerpts"]
  Source --> Generation["Opt-in local generation"]
  Generation --> Verify["Supplied citation check"]
```

The default vectorizer uses deterministic signed word and character-trigram feature hashing.
It handles some morphological variation, not learned meaning. The optional Ollama
adapter uses normalized vectors from `/api/embed`, with batched bounded input
and checked dimensions. BM25 and vector candidates are merged by reciprocal rank,
not by treating raw similarity as a probability. Gates are heuristic, not calibrated.

The 50-case synthetic evaluation contains 36 answerable and 14 unrelated
questions, including harder morphological and misspelling variants. Hybrid
retrieved 33/36 correct first sources versus lexical 32/36, and both correctly
abstained on 14/14. Three difficult questions remain misses in hybrid mode.
Do not claim semantic superiority from this limited corpus. Real model embedding
and generation branches are mock-tested but not run against a real model.

## Fetch-compatible route adapter (Next.js style)

```ts
import { withPolicy } from './forge-adapters.ts';

// Implement these functions using the application authentication and scoped repository.
export const GET = withPolicy(
  {
    action: 'read',
    authenticate: async (request) => authenticateRequest(request),
    loadResource: async (request, principal) => findResourceWithinTenant(request, principal),
  },
  async (_request, _principal, resource) => Response.json({ id: resource.id }),
);
```

This is a framework-independent Fetch handler shape, not an installed Next.js
application. The Express-style `policyMiddleware()` provides the equivalent
structural adapter; the app provides real middleware wiring. Never accept
client-asserted roles or tenant ownership. Every protected mutation must enforce
the tenant transactionally. Unit tests use standard Request/Response and response
stubs, not installed framework servers.

## Durable transactional idempotency

```mermaid
flowchart TD
  Input["Authorized validated request"] --> Begin["BEGIN IMMEDIATE"]
  Begin --> Check{"Existing scoped key?"}
  Check -->|Same fingerprint| Replay["Replay stored JSON"]
  Check -->|Different fingerprint| Conflict["Rollback / conflict"]
  Check -->|New| Mutation["Same SQLite DB mutation"]
  Mutation --> Record["Insert idempotency record"]
  Record --> Commit["COMMIT both writes"]
  Mutation -->|Failure| Rollback["ROLLBACK both writes"]
  Record -->|Failure| Rollback
```

```js
import { DurableIdempotencyStore } from './forge-durable.mjs';
const store = new DurableIdempotencyStore('./example.sqlite');
try {
  store.initialize('CREATE TABLE IF NOT EXISTS items (name TEXT NOT NULL) STRICT;');
  const context = {
    tenantId: 'demo-tenant', actorId: 'demo-user', operationId: 'create-item',
    key: 'synthetic-request', requestBytes: '{"name":"sample"}'
  };
  console.log(store.run(context, db => {
    db.prepare('INSERT INTO items (name) VALUES (?)').run('sample');
    return { saved: true };
  }));
} finally { store.close(); }
```

Run on Node 24; node:sqlite is built in. All database mutations and the stored
response commit together. A rollback discards database changes; reopening and
replaying the same scoped key returns the existing result. The callback must
perform **only trusted synchronous same-database work** and cannot control the
transaction or perform external effects. No arbitrary SQL from users, automatic
retention or cross-system exactly-once guarantees. Real services need authorized
tenant-scoped storage, durability settings, migrations, reconciliation, monitoring
and resource limits.
