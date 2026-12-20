# Forge Neural · v0.4.0

Neural (now part of [Nexus v0.5.0](NEXUS.md)) adds a real **opt-in Ollama** model path to the dependency-free Studio. The
offline mode remains extractive, not a language model. No weights, credentials,
telemetry, or external model API is bundled.

## Run locally

1. Install Ollama from its [official instructions](https://docs.ollama.com/).
2. Disable cloud functionality in the **daemon**, not only Forge:
   set `OLLAMA_NO_CLOUD=1` before starting `ollama serve` (or configure
   `disable_ollama_cloud: true` in Ollama's server configuration and restart).
3. Explicitly install suitable models on your own machine. For CPU-friendly
   examples, `ollama pull all-minilm:v2` and
   `ollama pull qwen2.5:0.5b-instruct-q4_K_M`. The first is a learned
   embedding model; the second is a compact chat model. Model licenses and
   compute/storage requirements apply; Forge does not redistribute models.
4. Start Forge:
   ```sh
   python studio_server.py --enable-ollama
   ```
5. Open http://127.0.0.1:8765 and choose **Neural**. Refresh installed models;
   choose matching embedding and chat models. Leave either blank for the
   corresponding offline default. Use synthetic data until you have verified
   daemon settings and model provenance.

## Actual paths

- **Model discovery:** GET loopback tags; non-cloud, installed models only.
  Model capability is selected by the user; not every model supports both
  chat and embeddings. No endpoint accepts arbitrary URLs or auto-pulls.
- **Semantic retrieval:** Ollama learned embeddings + cosine similarity + BM25
  reciprocal rank fusion. Configurable similarity threshold, not calibrated
  confidence. Two bounded in-memory embedding indexes keyed by model digest
  and corpus content. Five candidate results per ranker.
- **Streaming:** model’s native schema-constrained NDJSON content chunks → same-origin Studio
  NDJSON → provisional draft → final response if citation IDs are valid.
  If invalid, incomplete or timed out, use actual source excerpts. Stop aborts
  the browser request; model computation can continue briefly until the daemon
  observes disconnect or the bounded request ends. No fake token animation.
- **Conversation:** up to four prior turns scoped to the tab as untrusted
  context. Optional previous question expansion for follow-ups. Nothing is
  written to disk. Keep in mind that source line membership is not factual
  validation and previous context may influence generated content.
- **Model planner:** structured response proposes a sequence of 1–3 read-only
  `retrieve_evidence` or `compare_rankings` tools. Reject entire plan before
  execution if any proposed tool/argument is invalid. Ground the final response
  in the original query and bounded tool evidence. No filesystem, shell,
  arbitrary endpoint, external service, mutation or autonomous loop.
- **Evaluation:** run the existing 50 synthetic cases for BM25, hashed hybrid
  and optionally learned semantic hybrid. Report misses and false positives
  for unknown questions. Inference quality varies by model and threshold;
  no claim of general production accuracy.

## Security scope

Forge uses fixed loopback addresses, refuses environment proxies and redirects,
checks installed model names and rejects explicitly remote/cloud entries. The
daemon itself must be configured offline; Forge cannot attest to arbitrary model
runtime behavior. Imported text is untrusted and can contain prompt injection.
The model never receives permission to execute arbitrary actions. Streaming
drafts are explicitly labeled provisional; only final citation membership is
checked. Model output remains untrusted. SQLite document storage is plaintext.

## Verification

```sh
python -m unittest -v test_forge_rag.py test_forge_vectors.py test_studio.py test_neural.py
node --test forge.test.mjs forge-v2.test.mjs
python evaluate_hybrid.py
python test_studio_browser.py   # optional Playwright + Chromium
```

The offline suite uses deterministic mock responses only for model contracts;
it never represents those as actual LLM inference. For a live CPU smoke,
with the two models above explicitly installed and the local daemon running:

```sh
python test_neural_live.py
```

This smoke verifies learned vector dimensions and relative similarities, actual
chat fragments, real semantic retrieval and benchmark metrics, and reports
grounded generation/agent outcomes including safe rejection. The public GitHub
Actions live-model job runs only on manual dispatch or an explicit
`[neural-smoke]` commit marker. It provisions temporary CPU-only Ollama with
cloud disabled and the two public models, uses synthetic data and removes the
daemon. No deployment, paid API, uploaded model weights or persistent hosting.

## Flow
```mermaid
flowchart TD
  U[Neural Lab] --> S[Loopback Studio API]
  S --> R[BM25 plus learned or hashed vectors]
  R --> E[Current source evidence]
  E --> C[Optional local Ollama streaming]
  C --> D[Provisional draft]
  D --> V{Citation IDs valid?}
  V -->|Yes| F[Generated response]
  V -->|No| X[Extractive fallback]
  S --> P[Model planner]
  P --> G{Validate entire plan}
  G -->|Allowed| T[Read-only retrieval tools]
  G -->|Rejected| N[No tool execution]
  T --> E
```
