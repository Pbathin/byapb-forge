<div align="center">

# BYAPB Forge
**Local-first AI engineering intelligence**

Explore codebases, retrieve grounded evidence, compare snapshots and experiment with reliable engineering patterns — on your own machine.

[![Verification](https://github.com/Pbathin/byapb-forge/actions/workflows/verify.yml/badge.svg)](https://github.com/Pbathin/byapb-forge/actions/workflows/verify.yml)

**Version 1.0.0 · MIT licensed · Local-first**

[Quick start](#quick-start) · [Intelligence Studio](#intelligence-studio) · [Verification](#verification) · [Release notes](RELEASE.md)

</div>

## Why Forge?

Forge is an original reference project for developers learning how AI-powered engineering tools work. It combines real, opt-in local inference with inspectable retrieval, static code intelligence, and reusable reliability and security patterns.

The default Studio runs with **Python 3.11+, no runtime dependencies, zero API keys and no mandatory cloud services**. Local model inference is optional; install and verify Ollama models separately. The project is not a production multi-user platform.

## Quick start

```sh
git clone https://github.com/Pbathin/byapb-forge.git
cd byapb-forge
python forge.py doctor
python forge.py start --open
```

Open **http://127.0.0.1:8765** locally if the browser does not open. Stop with Ctrl+C. On Windows, use `py` instead of `python` if necessary.

For automation: `python forge.py --version`, `python forge.py doctor --json`, and `python release_smoke.py`.

## Intelligence Studio

| Workspace | Purpose |
| --- | --- |
| Retrieval | Inspect BM25, hashed vectors, hybrid ranking and cited excerpts. |
| Neural | Stream actual optional local model inference, learned embeddings and controlled model-planned workflows. |
| Documents | Index trusted text documents in a bounded local corpus. |
| Nexus | Index source collections; inspect static symbols, imports and persistent vector indexes. |
| Cortex | Review a proposed change, inspect affected sources, and converse across selected collections. |
| Atlas | Save project-scoped workspaces, trace architecture, compare snapshots and export evidence. |
| Evaluation | Benchmark retrieval against transparent synthetic questions and inspect misses. |
| Workflows | Trace bounded, deterministic or validated model-planned tool execution. |
| Security | Explore tenant-aware authorization, structured redaction and deny-by-default tool policy. |

[Studio guide](STUDIO.md) · [Neural](NEURAL.md) · [Nexus](NEXUS.md) · [Cortex](CORTEX.md) · [Atlas](ATLAS.md)

### Example: investigate Forge's own code

1. Open **Nexus** and import the four local public files `forge_rag.py`, `forge_vectors.py`, `forge_hybrid.py` and `evaluate_hybrid.py` as a collection.
2. In **Atlas**, link the collection to a project.
3. Inspect the import graph, or ask: **How does feature_vector use signed feature hashing and trigrams?**
4. Review the selected source and exact line evidence. Import a separate snapshot to compare changes.

Run the reproducible public-code smoke without opening a browser:

```sh
python release_smoke.py
```

The smoke uses disposable SQLite data, four public files and three known-source questions. It measures top-three expected source retrieval, source integrity, import graph, comparison and restart persistence.

### Architecture

```mermaid
flowchart LR
  U[Local browser · nine workspaces] --> A[Loopback HTTP API]
  A --> P[Project and source services]
  A --> R[Hybrid retrieval]
  P --> D[(Local SQLite)]
  D --> R
  R --> E[Extractive cited evidence]
  R --> O[Optional installed offline Ollama]
  O --> V[Citation membership validation]
  P --> G[Static architecture and comparison]
  G --> U
  E --> U
  V --> U
```

Imported data is stored locally in plaintext SQLite. Code is parsed, never executed; analysis does not mutate indexed source. Static imports and symbols are approximations, not exhaustive runtime call graphs. Optional local inference does not require cloud APIs; verify your chosen model and daemon independently.

## Engineering utilities

Node.js 24+ enables the JavaScript/TypeScript reference utilities. For Studio alone, Node is not required.

| Pattern | Implementation |
| --- | --- |
| Tenant-aware policy and structured redaction | [forge-security.mjs](forge-security.mjs) |
| Bounded retry, deadlines and cancellation | [forge-retry.mjs](forge-retry.mjs) |
| Scoped idempotency and coalescing | [forge-idempotency.mjs](forge-idempotency.mjs) |
| Durable same-database transactions | [forge-durable.mjs](forge-durable.mjs) |
| HTTP and middleware adapters | [forge-adapters.ts](forge-adapters.ts) |
| Grounded lexical retrieval | [forge_rag.py](forge_rag.py) |
| Hybrid retrieval and optional semantic embedding | [forge_vectors.py](forge_vectors.py) |

```js
import { authorize } from './forge-security.mjs';

const actor = { id: 'demo', tenantId: 'tenant-a', roles: ['editor'] };
const resource = { id: 'record-demo', tenantId: 'tenant-a' };
console.log(authorize(actor, 'write', resource));
```

These are reference patterns with explicit boundaries: trusted authentication context, same-database transactions, and configured retention are required for real systems. See [architecture trade-offs](ARCHITECTURE.md).

## Optional real local AI

Start your independently installed and verified offline Ollama daemon, then:

```sh
python forge.py start --enable-ollama --open
```

Select an available installed chat or embedding model in the relevant workspace. Default hashed features are **not learned semantic embeddings**. In learned-embedding mode, bounded UTF-8 segmentation and normalized pooled vectors avoid silently truncating long source inputs. Compatibility and quality depend on the model and hardware; no weights are downloaded automatically.

## Verification

```sh
node --test forge.test.mjs forge-v2.test.mjs
python -m unittest -v test_forge_rag.py test_forge_vectors.py test_studio.py test_neural.py test_nexus.py
python release_smoke.py
python evaluate_rag.py
python evaluate_hybrid.py
```

The 50-question synthetic evaluation is intentionally transparent:

| Metric | BM25 | Hashed hybrid |
| --- | ---: | ---: |
| Top-1 correct (36 answerable) | 32/36 | 33/36 |
| Hit@3 (36 answerable) | 32/36 | 33/36 |
| Mean reciprocal rank | 0.8889 | 0.9167 |
| Correct abstention (14 unanswerable) | 14/14 | 14/14 |

Three answerable questions still miss in the hybrid baseline. These figures are reference-corpus results, not a claim of production AI accuracy. The [evaluation cases](retrieval_cases.json) remain available for review.

### Release verification

See [release readiness and exact verification commands](RELEASE.md). The release candidate embedding correction passed [standard and live-model CI](https://github.com/Pbathin/byapb-forge/actions/runs/50823152968). The subsequent SQLite transaction-lifecycle correction passed [Ubuntu and Windows portability tests](https://github.com/Pbathin/byapb-forge/actions/runs/50824940712). The final candidate passed [cross-browser CI](https://github.com/Pbathin/byapb-forge/actions/runs/50825396870) and [Linux/Windows portability](https://github.com/Pbathin/byapb-forge/actions/runs/50825473316). See the latest CI status for the versioned release. Physical-device and native Safari testing remain distinct from browser-engine emulation. Actual browser screenshots can be captured with `python capture_release.py --output screenshots` after installing optional Playwright Chromium; no synthetic previews are represented as actual screenshots.

## Responsible use

- This is a trusted-local engineering reference, not production authentication or a security certification.
- Never expose the loopback service through public tunnels or import confidential data without permission.
- Reports and the SQLite database are plaintext. Review exports before sharing.
- No telemetry, paid inference API, deployment or npm publishing is required.
- [Security policy](SECURITY.md) · [MIT license](LICENSE) · [Architecture](ARCHITECTURE.md)

---

**[byapb.](https://byapb.com)** — Software engineering × artificial intelligence
