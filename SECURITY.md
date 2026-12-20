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
