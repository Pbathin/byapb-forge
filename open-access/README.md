# Forge X — Open Access

A separate, browser-first demonstration of BYAPB Forge. The stable local v1.0.0 release and its SQLite/Ollama backend are unchanged.

**Prepared target:** `https://forge.labs.byapb.com` (not deployed). No accounts, uploads, third-party frontend scripts, employer data or private repository access. Open Access uses six original synthetic source files and five guided investigations; local evidence is curated and the source explorer is a deterministic keyword search, not semantic vector retrieval.

## Explore locally without an account

Requires Node.js 24+ for build and tests, Python 3 for preview.

```sh
cd open-access
node build.mjs
python -m http.server 8090 --bind 127.0.0.1 --directory dist
```

Open http://127.0.0.1:8090. The static preview intentionally has no API and stays in Offline Evidence mode. No model call is simulated in the application.

```sh
node --test open-access.test.mjs
python -m pip install playwright
python -m playwright install chromium firefox webkit
python browser_test.py --engines chromium firefox webkit --screenshots
```

Browser tests explicitly intercept the API to exercise success and quota failure; these fixtures are **not live provider inference**. Tests use local synthetic data. For a no-deployment configuration check:

```sh
node build.mjs
npx --yes wrangler@4.176.0 deploy --dry-run --outdir .wrangler/dry-run
```

This is a local bundle check only. Do not run a normal deployment until the owner approves.

## Architecture

```mermaid
flowchart LR
  B[Browser] --> S[Static assets and local search]
  B -->|Selected scenario ID only| W[Same-origin Worker]
  W --> R[Rate limit]
  R --> D[SQLite Durable Object: daily reservations]
  D --> A[Workers AI: fixed Gemma 4 model]
  A --> C[Source ID membership check]
  C --> B
  W -. unavailable .-> B
```

- UI: responsive HTML, CSS, JavaScript ES modules; no external fonts, framework or required frontend dependency. Build copies exactly six public assets.
- Model: `@cf/google/gemma-4-26b-a4b-it`, chosen from Cloudflare's November 2026 replacement recommendations. The real integration calls `env.AI.run` with a fixed server-owned prompt, no tools, up to 256 output tokens. The model may still make mistakes. Missing or non-member source references cause a clear fallback instead of a misleading answer.
- Boundaries: only five allowlisted scenario IDs accepted (128-byte maximum JSON body); explicit same-origin checks; no arbitrary prompt, file upload, URL fetch, user data, tool execution, API key or browser-side model credentials.
- Cost controls: Workers Free, three requests/minute per connection address per Cloudflare location (approximate), 40 globally reserved calls per UTC day using a single SQLite-backed Durable Object (atomic conditional update, persists only day/count, failed calls still count). The provider has its own account-wide free quota; other Workers can consume it. No paid-tier fallback. No automatic retries; disabled/unavailable AI always leaves offline evidence available.
- Privacy: the Cloudflare rate limiter processes a platform-provided client IP, which Forge does not persist. Application code logs neither user inputs nor model results. Observability is disabled for this Worker; provider infrastructure may still process request metadata. Only fixed synthetic text is sent to the AI provider. Do not claim anonymous or zero provider logging.
- Security: CSP and other static headers; API no-store, no permissive CORS, bounded input/output, text-only rendering; rate cap is not a denial-of-service guarantee. The site is a demonstration, not a multi-tenant service or authentication boundary for sensitive data.

## Approval and deployment gate — not executed

1. Confirm the existing Cloudflare account is on Workers Free, with **no paid services or card**. Verify current [AI pricing](https://developers.cloudflare.com/workers-ai/platform/pricing/) and [model availability](https://developers.cloudflare.com/changelog/post/2026-11-05-planned-model-deprecations/). If the model or any binding requires a payment method, keep AI disabled and stop.
2. Verify a read-only DNS/Worker route inventory for the exact hostname `forge.labs.byapb.com`, that no CNAME/Worker route conflicts exist, and that the rate-limit namespace ID is unique within the account. No wildcard or root domain changes. Existing engagement/portfolio routes must remain untouched. Do not register a new domain.
3. The Wrangler config defaults to `AI_ENABLED=false`, `workers_dev=false`, preview URLs disabled, one exact custom domain, no scheduled jobs or deploy workflow. After explicit owner approval, use a **separate** Worker. Keep AI disabled until the static smoke and binding checks pass. Do not use remote development, temporary deployment, or preview URLs to bypass approval.
4. Check TLS, exact hostname, response headers, static source search and fallback. Confirm no Worker secrets are exposed. Enable only the free AI binding after plan verification. Test actual provider output, allowed references, repeated calls, quota exhaustion and disabled mode on the approved host. Confirm the other BYAPB sites still respond unchanged. If live AI fails, switch it off; offline demo stays useful.
5. After verification, optionally update portfolio/LinkedIn links only with approval.

See [Workers static assets](https://developers.cloudflare.com/workers/static-assets/binding/), [Durable Objects free-tier limits](https://developers.cloudflare.com/durable-objects/platform/pricing/), [rate limiting](https://developers.cloudflare.com/workers/runtime-apis/bindings/rate-limit/) and [custom domains](https://developers.cloudflare.com/workers/configuration/routing/custom-domains/).

## Verification status

The local Forge suite passed 155 Python + 31 Node tests; the public-source smoke passed (expected source in top three in all three questions). Open Access passed 31 Node tests, including a real Node SQLite atomic budget implementation with a test adapter. The browser test suite and dry-run configuration checks are included for CI. The actual Cloudflare inference, DNS, free-account eligibility and hosted smoke must be verified after deployment approval. The test adapter is not Cloudflare's own runtime.

MIT license inherited from the root repository.
