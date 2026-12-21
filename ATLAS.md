# Forge VII — Atlas

**Project-scoped engineering intelligence · v0.7.0**

Atlas connects already-indexed Nexus collections into durable local workspaces. It does not duplicate, clone or execute the source files.

## Get started

Python 3.11+; run from the repository directory:

```sh
python forge.py doctor
python forge.py start --open
```

Open the printed loopback URL manually if the browser does not open. Stop with Ctrl+C. Use `--database ./my-workspace.sqlite` to choose the local database (keep it outside a tracked Git directory). On Windows, `py` may replace `python`. No npm or pip install, model download, API key or deployment is required. For explicitly enabled, already installed offline Ollama models, add `--enable-ollama`.

## Work with a real source snapshot

1. In Nexus, stage the built-in synthetic example or explicitly select trusted local source files. For a real public example, select Forge's own `forge_rag.py`, `forge_vectors.py`, `forge_hybrid.py` and `evaluate_hybrid.py`. Import as `forge-public`.
2. Open Atlas, name a new project, link that collection, and save.
3. Explore architecture. Filter by path, inspect imports and consumers, navigate with arrow keys, or open the indexed source.
4. Search project evidence: try **feature_vector signed feature hashing trigrams** with the default offline hashed features, or select an explicitly enabled local embedding model. Inspect citations.
5. To compare versions, explicitly import a second snapshot in another Nexus collection. Link both collections, save, choose baseline and candidate, and compare.
6. Export the comparison or evidence report if useful. Reports may contain sensitive source-derived text. Review before sharing.
7. Archive a project to pause analysis; restore it to resume. Removing archived metadata leaves the indexed source intact.

```mermaid
flowchart LR
  A[Atlas project] --> B[Saved collection links]
  B --> C[(Nexus source snapshots)]
  C --> D[Static graph and indexed source]
  C --> E[Scoped hybrid retrieval]
  C --> F[Explicit snapshot comparison]
  D --> G[Local workspace]
  E --> G
  F --> G
  G --> H[Explicit plaintext export]
```

## Boundaries

- Up to 12 saved projects, three existing collections per project; Nexus retains its own source and collection caps.
- Each analysis checks the saved metadata revision and uses one transactional source snapshot. Collection deletion automatically removes links and increments affected project revisions. Recreating a collection with the same name does not silently re-link it.
- A project revision tracks metadata, not a Git commit or immutable file version. Source imports can change between requests; comparison includes SHA-256 content digests. Static imports, symbols and line alignment are approximate; no runtime call graph, Git history, or exhaustive semantic change proof.
- Project retrieval uses only linked source snapshots on the server. Default hashed features are not learned embeddings; Atlas returns extractive cited evidence. Optional embeddings use the already installed local Ollama daemon. Long inputs are split into conservative UTF-8 byte segments and normalized, byte-weighted pooled vectors; daemon truncation remains disabled. This preserves non-whitespace evidence but does not guarantee compatibility with every tokenizer or model. Existing embedding cache keys are versioned for this change.
- The local database and downloaded exports are plaintext. No multi-user security boundary, telemetry, source execution, cloud model downloads, or deployment. Never ingest employer or private code without permission.

## Verification

```sh
python -m unittest -v test_nexus.AtlasTests test_nexus.NexusHTTP
python -m unittest -v test_forge_rag.py test_forge_vectors.py test_studio.py test_neural.py test_nexus.py
```

The tests cover restart persistence, bounded membership, archive/remove, revision conflicts, source isolation, source deletion, real public Forge source retrieval and comparison, and API boundary behavior. The optional browser checks require Playwright browser engines. To capture actual screenshots with installed Chromium:

```sh
mkdir -p screenshots
STUDIO_SCREENSHOTS=screenshots python test_studio_browser.py
```

On PowerShell set `$env:STUDIO_SCREENSHOTS = "screenshots"` first. Screenshots use test fixtures; do not commit private workspace captures. The optional live smoke uses real, separately installed local models and verifies scoped retrieval with public Forge source.
