# Forge Nexus · v0.5.0 foundations

**Cortex v0.6.0 extends Nexus:** see [CORTEX.md](CORTEX.md) for incremental source-vector reuse, multi-collection chat, architecture and impact analysis.

Nexus is an extension of the existing local-first Forge Studio. It adds a bounded
source collection workspace, static source inspection, persistent learned-vector
indexes, model benchmarking and an interactive executed-workflow trace. It does
not clone Git repositories, execute imported code or deploy applications.

## Start

```sh
python studio_server.py
```

Open http://127.0.0.1:8765 and choose **Nexus**. Stage the synthetic sample
codebase or explicitly select UTF-8 source files in the browser, review the
file list, set a collection name, and click Import. Collections are isolated
retrieval scopes. The existing "all" and "local" scopes also include imported
Nexus passages. For source changes, import the same relative path again into
the same collection; its source ID is retained and vector indexes invalidated.
The source explorer displays symbols, dependency edges, extracted chunks and
original source line numbers.

### Supported sources and limits

- Text and Markdown; heading-aware chunks.
- Python: AST symbols and imports (no code execution).
- JavaScript / TypeScript: static import and declaration heuristics, not a
  full parser. Other allowlisted text languages receive bounded line chunks.
- Text PDF: optional `pypdf`; install explicitly with
  `python -m pip install pypdf==6.21.4`. Select one trusted PDF (maximum
  500 KB, 12 pages, 12,000 extracted characters). The fixed extraction worker
  has a timeout and best-effort POSIX CPU/memory limits. No OCR, password
  handling, embedded script execution or layout fidelity guarantee. PDF
  citations refer to extracted text line ranges; page markers are included.
- Maximum 10 files / 40,000 characters / 64 KB JSON text request per batch;
  12,000 characters per text file, 800 per line, 40 total source files,
  8 collections and 500 Nexus chunks. Larger repositories should be sampled,
  not silently truncated. Folder selection depends on browser support.
- Hidden paths, path traversal, generated dependencies, secret-like filenames
  and common credential signatures are rejected. These checks are heuristic,
  not a comprehensive secret scanner. Never import employer, personal,
  proprietary, or sensitive data without authorization.

No server file path is accepted. Bytes are provided by a browser file picker
to the loopback service. No shell, clone, package installation, remote upload
or arbitrary network access is triggered by import.

## Persistent learned vectors

Start the existing Ollama daemon with cloud disabled and launch
`python studio_server.py --enable-ollama`. Select an explicitly installed
embedding model. Nexus keys SQLite vector indexes by exact model name, model
digest, corpus digest and format version. On restart it restores validated
vector data and only embeds the new query. The vector cache stores no query /
answer history. Missing, incompatible or malformed entries rebuild safely.
Mutation/deletion atomically invalidates whole-corpus indexes; Cortex retains only reusable vectors for unchanged sources. A generation
counter prevents an in-flight build from persisting after invalidation.

The whole-corpus cache is bounded to six entries and 24 MB of vector BLOB data with
least-recently-used persistent eviction; two indexes are held in memory.
Only learned embedding indexes are persisted; hashed features are an offline
baseline. SQLite storage is plaintext. Clear persisted vectors from Nexus
without deleting source files. Deletion is logical, not forensic secure
erasure; remove the database while Studio is stopped for a reset.

## Benchmark and workflow

Benchmark compares BM25 and hashed hybrid with up to two installed embedding
models on the same fixed 50-question sample dataset. Measures first hit,
hit@3, MRR, unknown abstention, per-query failures, index build/load time,
p50 and p95 search latency. Model runtimes and caching vary; results are
synthetic, not general-purpose accuracy or calibrated confidence.

Executed workflows now present clickable steps and a detail panel, with arrow
keys and Home/End navigation. The source explorer resolves selected same-
collection static imports; unresolved or external references remain visible.
This is not a runtime call graph or proof of code correctness.

## Verification

```sh
python -m unittest -v test_forge_rag.py test_forge_vectors.py test_studio.py test_neural.py test_nexus.py
node --test forge.test.mjs forge-v2.test.mjs
python evaluate_hybrid.py
```

For browser development tests:
```sh
python -m pip install playwright==1.62.0
python -m playwright install --with-deps chromium firefox webkit
python test_studio_browser.py
python test_nexus_cross_browser.py
```

For genuine offline model comparison, explicitly install `all-minilm:v2`,
`all-minilm:33m`, and (for Neural generation verification)
`qwen2.5:0.5b-instruct-q4_K_M` in the cloud-disabled Ollama daemon:
```sh
python test_neural_live.py
python test_nexus_live.py
```

The disposable public CI runner tests only synthetic sources and public model
weights on standard free GitHub Actions runners. No model weights are published
or persisted as artifacts. No service is deployed.

```mermaid
flowchart TD
  A[Explicit browser file selection] --> B[Validation and bounded chunking]
  B --> C[(Local SQLite source collections)]
  C --> D[Static symbols and dependency map]
  C --> E[BM25 and learned or hashed embeddings]
  E --> F[(Bounded local learned-vector cache)]
  E --> G[Scoped source retrieval]
  G --> H[Optional citation-bound local generation]
  G --> I[Interactive read-only workflow evidence]
```
