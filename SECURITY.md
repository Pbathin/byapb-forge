# Security and privacy

This is an educational reference toolkit, not a production security product,
authentication implementation, security certification or guarantee.

- The bundled corpus and examples are synthetic.
- No tokens, real customer data, private repo material or employer code are needed.
- Keep actual credentials outside the repository; do not commit environment files.
- Run the default workflows offline. Only explicit --ollama-model invokes the local daemon.
- Use a verified installed offline model. The loopback URL, disabled proxies,
  blocked redirects and cloud-name rejection limit the client path, but do not
  attest what software or model is running behind that local endpoint.
- The optional model has no tools and citations must refer to supplied source
  IDs. It can still hallucinate, ignore instructions or misinterpret evidence.
- Never ingest confidential documents without appropriate permission, isolation
  and a retention policy.
- Authorization only evaluates a trusted principal and resource; it does not validate tokens.
- Redaction is limited to known structured keys. Use an allowlist and never log secrets.
- In-memory idempotency is a demonstration; do not use for real payments or
  irreversible side effects without durable transactions and recovery logic.

For a suspected vulnerability, please contact the maintainer privately through
the professional contact link on https://byapb.com. Do not put secrets,
sensitive datasets or working exploit payloads in a public report.

## Forge II additions

- Hashed feature vectors are non-semantic, deterministic and local. Optional learned
  embeddings require a verified installed offline model; the client does not
  attest the daemon or model. Similarity is not confidence.
- The Fetch/Express structural adapters require trusted authentication, validated
  roles and tenant-scoped data access. The adapter does not validate tokens or
  implement framework-specific request identity.
- SQLite durable idempotency demonstrates a single database transaction and
  rejects asynchronous callbacks. It is not a distributed or exactly-once
  external-effects solution; never perform remote calls inside the transaction.
  Plan retention and access controls; the demonstration does not delete keys.
- CI is verification only, with read-only repository token permissions, short
  timeouts and standard public runners. No deployment, secrets or publishing.

## Intelligence Studio
Studio is loopback-only, same-origin, local plaintext SQLite. Static paths are explicitly allowlisted, writes require the same Origin, and request size is capped. No authentication, production rate limiting, or encryption at rest is implemented. Never publish the server or use confidential documents. See [Studio privacy and limitations](STUDIO.md).

## Neural local inference
Opt-in model inference uses loopback-only endpoints; disable Ollama cloud at daemon startup. Model plan allowlist is validated before any tool runs. Streamed drafts are provisional; citation membership alone does not guarantee correctness. See [Neural limitations](NEURAL.md).

## Nexus source intelligence and cache
Nexus only accepts explicitly staged browser-provided text/PDF bytes; paths are validated metadata, never opened on the server. Code is parsed, never executed. Secret filters are heuristic, not a guarantee. PDF extraction is an optional fixed worker with time and size limits; use trusted PDFs. Learned vectors and imported source are stored in local plaintext SQLite. Mutations clear persisted indexes; no secure erasure is promised. See [Nexus limits](NEXUS.md).

## Cortex v0.6.0

Impact analysis uses verified baseline hashes, bounded text and static relationships. It never executes or applies proposed source. Multi-collection retrieval accepts only one to three distinct existing collections. Prior turns are untrusted transient context. Report downloads are explicit plaintext exports; inspect for confidentiality before sharing. The bounded per-source vector cache stores only embeddings and source identifiers; changed/deleted source entries are removed transactionally. Whole-index invalidation and epoch checks prevent stale writes. Explicit clear clears both caches. The model monitor uses a fixed loopback endpoint only after opt-in; no cloud services or telemetry. See [CORTEX.md](CORTEX.md) for limitations.

## Atlas v0.7.0

Atlas stores only project membership metadata referencing existing Nexus collections. Saved metadata revisions reject stale edits and stale analysis requests. Scoped analysis captures project metadata and sources in a single read transaction; caller scope overrides are ignored. Last-source deletion drops collection links transactionally, and same-name recreation requires explicit relinking. Archiving and removing project metadata do not erase source. Project-scoped evidence and comparison exports may contain private information; review before sharing. This is not a user authorization boundary. See [ATLAS.md](ATLAS.md).
