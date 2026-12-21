# BYAPB Forge

**New in v0.7.0 — Atlas:** [persistent project workspaces, scoped source intelligence, snapshot comparison, architecture navigation and local reports](ATLAS.md).

[![Verification](https://github.com/Pbathin/byapb-forge/actions/workflows/verify.yml/badge.svg)](https://github.com/Pbathin/byapb-forge/actions/workflows/verify.yml)

## Intelligence Studio

**Forge v0.7.0** provides a local-first interactive AI engineering playground: inspect hybrid retrieval, import plain-text documents, run the synthetic benchmark, trace bounded tool workflows, and test tenant-aware authorization and redaction.

```sh
python forge.py doctor
python forge.py start --open
```

Open http://127.0.0.1:8765 on your machine. No install, API key, cloud service or deployment required for default use. [Studio guide and architecture](STUDIO.md). Optional local Ollama models are explicitly opt-in. Neural adds real streamed inference, learned semantic embeddings, bounded model-planned workflows and model evaluation. See [Neural setup, architecture and verification](NEURAL.md). Nexus adds bounded local codebase and Markdown/PDF text intelligence, persistent learned vector indexes, multi-model benchmarking and interactive trace inspection. [Nexus guide](NEXUS.md). Cortex adds read-only change impact analysis and local model monitoring. [Cortex guide](CORTEX.md). Atlas organizes indexed sources into local projects, compares explicit snapshots and exports evidence. [Atlas guide](ATLAS.md).


**Reusable engineering patterns · Local-first AI · Verifiable examples**

Version 0.7 — Atlas: project-scoped intelligence, above the existing reusable utilities.

[MIT License](LICENSE) · Node.js · Python · No dependencies

Forge is an original, small reference toolkit for developers building reliable,
security-aware applications and evidence-grounded AI features. It brings
architectural patterns to life as runnable examples with synthetic fixtures.
The default workflows have **zero third-party package dependencies, zero API keys,
zero cloud infrastructure and zero deployment**.

## Modules

| Module | What it demonstrates | Boundary |
| --- | --- | --- |
| [Tenant-aware policy](forge-security.mjs) | Deny-by-default roles and tenant boundaries | Not authentication; trusted context required |
| [Structured redaction](forge-security.mjs) | Nested key redaction, bounded traversal and non-mutation | Not a general secret detector |
| [Retry](forge-retry.mjs) | Explicit idempotency, bounded backoff, jitter and cancellation | Caller classifies errors and sets deadlines |
| [Idempotency](forge-idempotency.mjs) | Scoped key, request fingerprint, coalescing, TTL | One process, no durable exactly-once guarantee |
| [RAG pipeline](forge_rag.py) | BM25 lexical search, cited excerpts, evidence abstention | Synthetic corpus; not vector search |
| [Optional local AI](forge_rag.py) | Ollama chat adapter and returned citation validation | Requires an installed offline model |
| [Hybrid retrieval](forge_vectors.py) | Reciprocal rank fusion of BM25 and local vectors | Hashed features by default; optional learned embeddings |
| [TypeScript adapters](forge-adapters.ts) | Fetch-compatible handlers and Express-style middleware | Trusted authentication and scoped resource loader required |
| [Durable SQLite](forge-durable.mjs) | Replay after restart; domain mutation and record in one transaction | Same-database, synchronous effects only |

## Start in under a minute

Prerequisites: Node.js 24 (including built-in SQLite and native TypeScript stripping) and Python 3.11+. No runtime npm or pip packages to install. The optional strict type check uses TypeScript 5.9.3.
Run these commands from the repository root:

```bash
node demo.mjs
node --test forge.test.mjs forge-v2.test.mjs
python -m unittest -v test_forge_rag.py test_forge_vectors.py
python evaluate_rag.py
python evaluate_hybrid.py
python forge_hybrid.py "tenant-scoping authorizing"
python forge_rag.py "How should I retry transient errors?"
```

The RAG baseline prints exact source passages with line references. Ask a question
outside the corpus to see abstention.

```bash
python forge_rag.py "What is the population of Mars?"
```

### Optional local generation

After installing Ollama separately and verifying that your selected model runs
offline, for example a locally installed `qwen2.5-coder:3b` model:

```bash
python forge_rag.py "How should I retry transient errors?" --ollama-model qwen2.5-coder:3b
```

Model download and inference require your own storage and compute. Forge does
not use a paid API or download any model automatically. The client uses the
local [Ollama chat API](https://docs.ollama.com/api/chat). The original utility generation branch is contract-tested with a mock; later Studio releases include separate real-model CI smoke tests. Citation membership is checked, but claims still require review.

## Hybrid retrieval (Forge II)

The new path combines keyword BM25 and normalized hashed character n-gram vectors using reciprocal rank fusion. This offline vector baseline is **not** a learned semantic embedding model. The optional local Ollama embedding adapter uses the [embedding API](https://docs.ollama.com/capabilities/embeddings) and can be combined with local generation.

```bash
python forge_hybrid.py "tenant-scoping authorizing"
# With independently installed, verified offline models:
python forge_hybrid.py "tenant-scoping authorizing" --embedding-model nomic-embed-text --chat-model qwen2.5-coder:3b
```

Both optional HTTP adapters use loopback and refuse redirects and cloud-name models. The original utility adapters use mocked HTTP contracts; later Studio releases include separate live model verification.

## RAG example

```mermaid
flowchart LR
    Q["Question"] --> R["BM25 retrieval"]
    Q --> H["Local vector retrieval"]
    C --> H
    H --> F["Reciprocal rank fusion"]
    R --> F
    C["Synthetic corpus"] --> R
    F --> E{"Matching passages?"}
    E -->|No| A["Abstain"]
    E -->|Yes| S["Source IDs + excerpts"]
    S --> B["Offline extractive answer"]
    S --> M["Optional local model"]
    M --> V["Validate citation IDs"]
    B --> O["Output with evidence"]
    V --> O
```

## Reuse an engineering utility

```js
import { authorize } from './forge-security.mjs';

const actor = { id: 'demo', tenantId: 'tenant-a', roles: ['editor'] };
const resource = { id: 'record-demo', tenantId: 'tenant-a' };
const decision = authorize(actor, 'write', resource);

console.log(decision); // { allowed: true, reason: 'permitted' }
```

Read the [architecture patterns and decisions](ARCHITECTURE.md) before adapting
utilities to a real system. All demonstrations are intentionally self-contained.

## Historical Forge II utility baseline

| Local check | Result |
| --- | --- |
| Node engineering and adapter tests | 31/31 passed |
| Python RAG and vector tests | 28/28 passed |
| Strict TypeScript check | Passed (5.9.3) |
| Original retrieval smoke set | 9/9 passed |
| Expanded synthetic retrieval set | 50 questions; see below |
| Runtime packages | 0 |
| Paid services, deployment | None |

The expanded evaluation retains difficult spelling/morphology variants rather than hiding misses.

| Metric | BM25 | Hybrid |
| --- | ---: | ---: |
| Correct first source (36 answerable) | 32/36 | 33/36 |
| Hit@3 (36 answerable) | 32/36 | 33/36 |
| MRR (answerable only) | 0.8889 | 0.9167 |
| Correct abstention (14 unanswerable) | 14/14 | 14/14 |

Three answerable questions still return no evidence in hybrid mode. These are synthetic smoke checks, not a real-data accuracy benchmark. See [evaluation cases](retrieval_cases.json) and [evaluator](evaluate_hybrid.py).
Local tests ran on Node 24.24.0 and Python 3.12.16. For verification without a globally installed compiler, optionally run `npm exec --yes --package=typescript@5.9.3 -- tsc -p tsconfig.json` (downloads only a development tool).

## Design and responsible use

- [Architecture patterns and trade-offs](ARCHITECTURE.md)
- [Forge II adapter and SQLite examples](FORGE-II.md)
- [Security policy and limitations](SECURITY.md)
- [Synthetic reference corpus](forge_corpus.json)
- [MIT License](LICENSE)

Forge is a learning and engineering-reference project, not a production-ready
security or AI platform. It contains no private application code, employer
configuration or operational data. Contributions and improvements should include
clear boundaries, reproducible tests and a brief explanation of design decisions.

---

**[byapb.](https://byapb.com)** · Software engineering × artificial intelligence
