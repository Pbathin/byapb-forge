# Cortex · Forge v0.6.0

Cortex is a local-first engineering workspace on top of Nexus. No cloud account,
API key, production deployment, remote repository access, or imported code execution
is required. This is a bounded reference application, not a production code scanner.

## Quick start

Requires Python 3.11+. Run from the cloned source folder:

```sh
python studio_server.py
```

Open **http://127.0.0.1:8765/#cortex**. In Nexus, stage/import the synthetic
codebase or select trusted, authorized text files. Return to Cortex and choose a
collection. The default offline mode works without Ollama or third-party libraries.

For learned embeddings or local generation, install compatible Ollama models
yourself and run Ollama with cloud disabled; restart Studio explicitly:

```sh
python studio_server.py --enable-ollama
```

Select an installed chat or embedding model in Cortex. Compatible small models
include the previously verified `all-minilm:v2` embeddings and
`qwen2.5:0.5b-instruct-q4_K_M` chat. No model is pulled automatically. Optional
PDF extraction still requires the pinned pypdf dependency in NEXUS.md.

## Architecture & impact

The interactive explorer shows recognized intra-collection imports, consumers,
symbol counts and unresolved references. Select a text source to load its exact
indexed baseline. Paste a full proposed replacement; analysis checks that the
baseline SHA-256 still matches, compares line ranges and symbol declarations,
identifies added/removed resolved dependencies, and walks reverse dependencies
with cycle protection. Direct and transitive candidates are review targets—not
proof of runtime failure. Dynamic imports, aliases and external consumers can
be missed. It does not edit, execute, compile, or test proposed source.

An optional installed local chat model summarizes a bounded subset of static
findings only, not raw proposed text. Citation membership is verified, not
factual correctness; an invalid or incomplete response falls back to static
findings. The user can download a readable plain-text impact report; proposed
source is not persisted by comparison. Report exports may contain internal
names, so review them before sharing.

## Cross-collection conversation

Select one to three existing source collections explicitly. Retrieval uses only
the chosen collection passages (not the built-in sample, legacy documents, or
unselected collections); one query uses a single union index. Up to five source
excerpts are retrieved. Including the previous question is optional; the last
four turns are ephemeral and reset when collection choices change. The current
conversation can be explicitly exported as plain text. Generation is local
and evidence-bound, but no factual correctness guarantee is made.

## Incremental embeddings

The existing whole-corpus cache (six entries, 24 MB of vector BLOB data) remains
compatible. Cortex adds a separate bounded per-source cache (1,000 entries,
12 MB of vector BLOB data) keyed by model, digest, stable source ID, title and
exact passage text. On a changed collection, whole-index entries invalidate;
unchanged source vectors can be reused across index construction and restart.
An updated file's previous vectors are removed; only its new passages are
embedded. Identical reimports preserve the epoch and indexes. New or changed
files are validated before a transactional upsert. Source deletion removes its
own reusable vectors, while explicit cache clearing removes both caches.
Legacy document changes clear both caches. Generation checks prevent writes
from in-flight stale builds. SQLite is plaintext; logical deletion is not
forensic erasure. Cache counts describe the most recent index construction,
not necessarily each query. Query vectors and conversations are never cached.

Cortex uses the Ollama local-only running-model endpoint (see
https://docs.ollama.com/api/ps) after explicit opt-in to show reported loaded
model size, VRAM and context. No daemon requests are made if Ollama is disabled.
Results are snapshots; size is model-reported allocation, not process-wide RAM.
The monitor also shows actual vector cache bytes, not full SQLite file size.

## Verify

```sh
python -m unittest -v test_forge_rag.py test_forge_vectors.py test_studio.py test_neural.py test_nexus.py
node --test forge.test.mjs forge-v2.test.mjs
python evaluate_hybrid.py
```

With Playwright browsers installed, run `python test_studio_browser.py` and
`python test_nexus_cross_browser.py`. The existing opt-in real model test
`python test_nexus_live.py` includes selective re-embedding, impact model output,
and local model monitor assertions. Only synthetic source code and public
model weights are used on the standard public GitHub CI runners.

For saved project membership, project-scoped evidence and explicit collection comparison, see [Atlas v0.7.0](ATLAS.md). Cortex remains the proposed-change impact analysis workspace.
