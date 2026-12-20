# BYAPB Forge

**Reusable engineering patterns · Local-first AI · Verifiable examples**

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

## Start in under a minute

Prerequisites: Node.js 22+ and Python 3.11+. No npm or pip packages to install.
Run these commands from the repository root:

```bash
node demo.mjs
node --test forge.test.mjs
python -m unittest -v test_forge_rag.py
python evaluate_rag.py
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
local [Ollama chat API](https://docs.ollama.com/api/chat). The generation
branch is contract-tested with a mock; a live model was not exercised during
this release. Citation membership is checked, but claims still require review.

## RAG example

```mermaid
flowchart LR
    Q["Question"] --> R["BM25 retrieval"]
    C["Synthetic corpus"] --> R
    R --> E{"Matching passages?"}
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

## Verified baseline

| Local check | Result |
| --- | --- |
| Node engineering tests | 16/16 passed |
| Python RAG tests | 15/15 passed |
| Synthetic retrieval evaluation | 9/9 passed |
| Default runtime packages | 0 |
| Paid services, deployment | None |

Tests ran using Node 24.24.0 and Python 3.12.16. The retrieval evaluation is a small
synthetic smoke set, not a benchmark of accuracy on real data.

## Design and responsible use

- [Architecture patterns and trade-offs](ARCHITECTURE.md)
- [Security policy and limitations](SECURITY.md)
- [Synthetic reference corpus](forge_corpus.json)
- [MIT License](LICENSE)

Forge is a learning and engineering-reference project, not a production-ready
security or AI platform. It contains no private application code, employer
configuration or operational data. Contributions and improvements should include
clear boundaries, reproducible tests and a brief explanation of design decisions.

---

**[byapb.](https://byapb.com)** · Software engineering × artificial intelligence
