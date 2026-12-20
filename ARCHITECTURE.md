# Forge architecture patterns

Practical reference designs, not an assertion about a deployed application.
All fixtures and examples are synthetic. No employer source or configuration is used.

## 1. Tenant-aware authorization and modular services

```mermaid
flowchart LR
    Client --> API["API / authenticate"]
    API --> Principal["Trusted principal"]
    API --> Service["Application service"]
    Principal --> Policy["Pure policy evaluator"]
    Service --> Repo["Tenant-scoped repository"]
    Repo --> DB[("Data store")]
    Repo --> Policy
    Policy --> Decision{"Allow?"}
    Decision -->|Yes| Service
    Decision -->|No| Deny["Generic denial"]
```

**Boundary:** derive the principal and tenant server-side from validated authentication.
Load the resource with a tenant-scoped query. Use the pure policy evaluator on
a trusted resource, not on client-supplied ownership. In a real system, make the
database mutation itself tenant-scoped and transactional; prevent time-of-check /
time-of-use races. Authentication, token signature validation, resource ownership
and tenant membership remain external responsibilities.

Example: [forge-security.mjs](forge-security.mjs). Unit tests cover unknown roles,
invalid input, administrator cross-tenant denial and supported operations.
A real system also needs per-resource policies, audit records, database controls
and negative integration tests with independently authenticated tenants.

## 2. Reliable requests and idempotency

```mermaid
flowchart TD
    Req["Authenticated request"] --> Verify["Authorize and validate"]
    Verify --> Scope["Scope key and hash request bytes"]
    Scope --> Reserve{"Atomic reservation"}
    Reserve -->|Different fingerprint| Reject["Conflict"]
    Reserve -->|Existing matching work| Wait["Coalesce / replay"]
    Reserve -->|New| Work["Perform operation"]
    Work -->|Success| Save["Record result"]
    Work -->|Failure| Recover["Reconcile outcome"]
    Save --> Reply["Return result"]
    Wait --> Reply
```

The retry utility is deliberately separate: classify errors and require explicit
idempotency before multiple attempts. Configure overall deadlines with an
AbortSignal and honor it in the operation. A timeout does **not** establish
whether a write occurred; retries are unsafe unless the operation is genuinely
idempotent or backed by suitable durable idempotency records.

The v1 in-memory reference store coalesces concurrent work for one process and
retains successful results until TTL. Use the same canonical request bytes for
a repeated request. Authentication/authorization comes before replay. It does
not offer distributed exactly-once behavior, durable storage, cross-process
locking, eviction by byte count, transaction rollback or crash recovery.
A production adapter should use atomic durable reservations and a reconciliation
policy for uncertain side effects; generation of a new key is not a recovery strategy.

## 3. Local retrieval and answer generation

```mermaid
flowchart LR
    Corpus["Synthetic JSON corpus"] --> Chunk["Line-bounded passages"]
    Chunk --> Index["BM25 lexical index"]
    Question --> Retrieve["Rank and filter"]
    Index --> Retrieve
    Retrieve --> Match{"Evidence?"}
    Match -->|No| Abstain["Abstain"]
    Match -->|Yes| Evidence["Passages + source IDs"]
    Evidence --> Extract["Offline exact excerpts"]
    Evidence --> Opt["Optional local Ollama"]
    Opt --> Validate["Verify citation membership"]
    Validate -->|Valid| Answer["Answer + evidence"]
    Validate -->|Invalid| Reject["Reject output"]
    Extract --> Answer
```

The standard library baseline is lexical, not vector retrieval. The optional
model adapter sends only the question and bounded retrieved excerpts to a
loopback daemon. Documents are treated as data, and no model tools are supplied.
The deterministic smoke evaluation checks expected top-one sources and
out-of-domain abstention, not factual correctness or robustness to all attacks.
Citation membership validation does not prove an answer is entailed; review
the actual excerpts. The score threshold is heuristic and must be evaluated
against representative data before changing it.

**Forge II extension:** see [FORGE-II.md](FORGE-II.md) for hashed vectors, local model embeddings, reciprocal rank fusion, a 50-question smoke evaluation, typed route adapters and durable same-database idempotency. Reranking, persistent document ACLs, multi-tenant document indexing, tracing, abuse limits and real-data evaluations are not implemented.

## 4. Observability and privacy

Use correlation IDs, route identifiers and outcome categories, not raw requests.
Allowlist fields before calling the redactor; it redacts selected normalized
key names, not arbitrary secret strings. Don't use it on untrusted live object
graphs (for example, proxies). Protect audit records and define retention and
access rules. Keep model prompts and documents out of routine logs by default.

## Architecture decision records

| Decision | Alternative | Why | Trade-off |
| --- | --- | --- | --- |
| Built-in Node and Python libraries | A framework monorepo | Runnable with no package install or API keys | No framework integration or build pipeline |
| Pure deny-by-default policy | Inline route permission checks | Easy to test and reason about | Caller must authenticate and load trusted resources |
| Process-local idempotency reference | Redis or SQL implementation | Demonstrates contract without infrastructure | No persistence / distributed guarantees |
| BM25 + exact excerpts | Mandatory vector DB and LLM | Reproducible offline baseline | Limited semantic recall |
| Explicit optional local generation | Hosted model API | Avoid recurring inference costs | Local model setup, compute and quality vary |
