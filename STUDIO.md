# Forge Intelligence Studio

**Local-first AI engineering playground · Forge v1.0.0-rc.1**

This is a runnable browser-based reference application, not a cloud deployment. It uses native ES modules, accessible HTML/CSS components, the Python standard library HTTP server, and SQLite. Existing Forge II Python and Node APIs remain available.

## Start

Python 3.11+ is required for the studio. For the other Forge engineering utilities, use Node.js 24+. No npm/pip install, account, API key, build step or paid service is needed for the default studio.

```sh
python forge.py doctor
python forge.py start --open
```

Open **http://127.0.0.1:8765** in your browser. Keep the terminal running. Stop with Ctrl+C. Change the local port with `--port 8766`. The server only binds to 127.0.0.1; do not expose it through a proxy or tunnel.

## Modules

| Module | Working implementation |
| --- | --- |
| Retrieval | Actual BM25, hashed word/trigram feature vectors, cosine similarity and reciprocal rank fusion; adjustable scope, strategy and top-k; candidate ranks, source lines, elapsed time and extractive response. |
| Neural | Actual opt-in local model streaming, learned embeddings, in-memory conversation, controlled model planner. See [Neural](NEURAL.md). |
| Documents | Paste or import .txt/.md, title, capped text; three-line chunks, stored explicitly in SQLite; delete individually; sample/local/all scope. |
| Nexus | Local source collections, static code symbols/dependencies, persistent learned-vector indexes, benchmarking. See [Nexus](NEXUS.md). |
| Cortex | Interactive architecture, read-only change comparison, selected-collection chat, exports, incremental vector cache, local model monitoring. See [Cortex](CORTEX.md). |
| Atlas | Persistent local project workspaces, project-scoped retrieval, read-only snapshot comparison, filtered architecture navigation, exports. See [Atlas](ATLAS.md). |
| Evaluation | Run 50 fixed synthetic cases against BM25 and hybrid; top-1, hit@3, MRR, abstention and individual failures. Custom documents are excluded. |
| Workflows | Deterministic, bounded research/compare/audit workflows and real tool execution traces. No autonomous LLM or arbitrary shell/tool execution. |
| Security | Execute existing Forge tenant authorization and metadata redaction; simulate a deny-by-default tool allowlist. Not a penetration test or an LLM prompt-injection benchmark. |

## Optional offline Ollama

Start Ollama yourself with an already installed, verified non-cloud model. Then restart Forge explicitly:

```sh
python studio_server.py --enable-ollama
```

Expand **Optional local models** in the Retrieval module and enter the exact installed embedding model and/or chat model names. Leave either field blank to use the relevant offline default. For example, `bge-m3` for embeddings and `qwen2.5-coder:3b` for chat, if installed and suitable for your hardware. Ollama runs separately; Forge never downloads weights or contacts a model hosting service. Local model inference needs storage, RAM and compute. Check that the selected model is configured for offline inference before entering personal data. Generated answers are gated on supplied citation IDs, not verified factual correctness.

The default hashed feature vectors are **not** learned semantic embeddings. No actual local model is required to verify the offline baseline; existing adapter contract tests use mocks. The separate live smoke uses real installed public models and reports which modes work.

## Architecture

```mermaid
flowchart LR
  U[Local browser] --> UI[Native modular UI]
  UI -->|Same-origin JSON| API[Loopback Python API]
  API --> S[Studio services]
  S --> DB[(SQLite documents)]
  S --> C[Sample corpus]
  S --> R[Existing Forge retrieval]
  R --> O[Optional local Ollama]
  UI --> P[Existing authorization and redaction]
```

- `studio.html`, `studio.css`: responsive shell and design tokens, no remote assets.
- `studio-components.mjs`: reusable DOM primitives, forms, panels and evidence.
- `studio-app.mjs`: nine page modules, API state, routing and interaction.
- `studio_server.py`: loopback HTTP, bounded requests, static allowlist, origin checks and CSP.
- `studio_core.py`: SQLite document service, retrieval, evaluation and workflow orchestration.
- `test_studio.py`: persistence, retrieval, input constraints and HTTP boundary tests.
- `test_studio_browser.py`: optional Playwright integration and responsive viewport checks.

## Local privacy and limitations

By default the database is `.forge-studio.sqlite` next to the server. Set a different local location via `--database path/to/local.sqlite`. The database, WAL and journal files are ignored by Git. Local imports are plaintext, not encrypted; do not add employer or personal secrets. Removing documents excludes them from subsequent search, but is not forensic secure deletion. Delete the SQLite file after stopping the server to reset all local documents. No telemetry, no remote packages at runtime, no query history persisted. Imported documents are inserted as text, never HTML; all UI data uses text nodes. The server does not implement user authentication, multi-user isolation or production rate limiting. It is intended only for a trusted local machine. The app does not claim production security or calibrated AI confidence.

## Verification

```sh
python -m unittest -v test_forge_rag.py test_forge_vectors.py test_studio.py test_neural.py test_nexus.py
node --test forge.test.mjs forge-v2.test.mjs
python evaluate_rag.py
python evaluate_hybrid.py
```

Optional browser suite (development-only dependencies):

```sh
python -m pip install playwright
python -m playwright install chromium
python test_studio_browser.py
```

Set `CHROMIUM_PATH` if using an existing compatible Chromium binary. The suite covers all seven modules and six viewport sizes. The workflow uses standard public GitHub-hosted runners, no deployment or package publication.
