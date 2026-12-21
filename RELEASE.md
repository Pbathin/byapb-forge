# Forge IX — v1.0 release

**Version:** `1.0.0` — first stable local-first engineering toolkit release. Source-only; no deployment.

## Release gates

| Gate | Evidence |
| --- | --- |
| Standard engineering verification | `node --test forge.test.mjs forge-v2.test.mjs` |
| Offline Python verification | `python -m unittest -v test_forge_rag.py test_forge_vectors.py test_studio.py test_neural.py test_nexus.py` |
| Real public-code scenario | `python release_smoke.py` |
| Retrieval evaluation | `python evaluate_rag.py` and `python evaluate_hybrid.py` |
| Local-model verification | Optional `test_neural_live.py` and `test_nexus_live.py` with verified local models; required before stable release |
| Browser checks and screenshots | `test_studio_browser.py`, `test_nexus_cross_browser.py` and `capture_release.py` |
| Windows compatibility | Run the same commands with `py` on Windows or an explicitly dispatched standard public CI runner |
| Security and privacy | See [SECURITY.md](SECURITY.md); no private source or live data is needed |
| Stable tag | Create only after all release gates pass and the maintainer approves |

### Quick start and compatibility

Linux/macOS and Windows with Python 3.11 or newer:

```sh
python forge.py --version
python forge.py doctor --json
python forge.py start --open
```

On Windows, use `py` instead of `python` if configured. The launcher has no shell-specific startup commands, checks required local files, and opens only the loopback listener. Node.js 24+ is required solely for engineering utilities and Node tests. With Python alone, the default Studio needs no external packages.

To use a separate database in your home directory, pass `--database` with a path whose parent already exists. Avoid tracked folders and confidential data. Stop with Ctrl+C.

### Actual browser captures

Only install test dependencies if wanted, using your own environment:

```sh
python -m pip install playwright
python -m playwright install chromium
python capture_release.py --output screenshots
python test_studio_browser.py
```

For Firefox and WebKit engine checks, install those additional Playwright engines, then run `python test_nexus_cross_browser.py`. The screenshot script opens a real running application with explicitly imported public Forge source, waits for the rendered evidence/graph, then captures desktop (1440×900) and mobile (390×844) PNGs. It does not synthesize images or contact a deployed site. The screenshot folder is ignored by Git; review before intentionally sharing. Engine tests are not real physical-device tests.

### Local model verification

Enable Ollama only with installed and verified offline models. The optional live suite uses small public test models listed in [NEURAL.md](NEURAL.md) and [NEXUS.md](NEXUS.md). No commercial inference is required. Read [ATLAS.md](ATLAS.md) for input segmentation and cache-version details. A real-model HTTP 400 occurred in the earlier Atlas run; the segmented embedding fix passed the actual live-model check in [run 50823152968](https://github.com/Pbathin/byapb-forge/actions/runs/50823152968). Both tested learned embedding models retrieved the expected top source for 34 of 36 answerable synthetic questions and abstained on all 14 unanswerable questions. These are bounded tests, not production accuracy claims.

### Measured public source scenario

`release_smoke.py` creates an isolated temporary database and compares two explicit snapshots of four Forge source files (the second has one synthetic annotation). It verifies three known-source questions, reports each expected rank, recognizes five static import edges, checks project persistence across restart, and rejects foreign collection and cross-origin access. No employer or private repositories are examined. The expected source is required in the top three; this is a small regression scenario, not a benchmark of real-world AI quality.

### Verified release-candidate evidence

- [Standard and actual local-model CI](https://github.com/Pbathin/byapb-forge/actions/runs/50823152968), commit `42d33bb`: success; live Atlas real-source indexing, retrieval, persistence and incremental update.
- [Linux and Windows portability](https://github.com/Pbathin/byapb-forge/actions/runs/50824940712), commit `e6f7496`: success; public-source smoke, Python and Node tests, CLI diagnostics. The Windows cleanup failure was resolved by deterministically closing SQLite transaction connections.
- 184 unit tests passed at the final candidate (153 Python and 31 Node). The v1.0 suite passed 186 local unit tests (155 Python and 31 Node), including two new launcher/version integrity tests. The v1.0 public-source smoke ranked the expected file first for all three queries; source integrity, restart persistence and both access-rejection checks passed. Check exact release commit CI for hosted runner results.

- [Final candidate browser CI](https://github.com/Pbathin/byapb-forge/actions/runs/50825396870) and [portability CI](https://github.com/Pbathin/byapb-forge/actions/runs/50825473316), commit `228de5b`: success. Chromium, Firefox and WebKit engine testing and Ubuntu/Windows runners do not replace physical-device or native Safari testing.

### Change summary

- Atlas workspaces and snapshot comparison retained.
- Long embedding input segmentation with conservative UTF-8 byte budget, normalized pooling, no silent truncation and versioned cache keys.
- Cross-platform CLI version and JSON doctor; reproducible real-source smoke and actual browser capture command.
- Deterministic SQLite connection cleanup, collection-checkbox layout safety and geometry regression tests.
- Consistent version across Python CLI, package metadata and UI; expanded offline readiness checks and regression tests.
- Release documentation and explicit release gates.
- No hosted service, paid API, paid runner or deployment.

The stable tag describes a tested source release; it is not a security certification or a hosted deployment. Physical laptop/phone and native Safari verification require suitable real hardware. The app is a trusted-local development reference, not a production multi-tenant platform.
