# Implementation status

As of 2026-12-14, version 0.1.0 (prepared for PyPI; published only when the `v0.1.0` tag is approved).

## Phase 0 — foundations

| Deliverable | Location | Status |
|---|---|---|
| Competitive analysis | docs/COMPETITIVE_ANALYSIS.md | Done |
| Product requirements | docs/PRODUCT_REQUIREMENTS.md | Done |
| Architecture | docs/architecture/ARCHITECTURE.md | Done |
| ADRs 0001–0008 | docs/architecture/adr/ | Done |
| BIR specification + JSON Schema | docs/specifications/BIR.md, schemas/bir-0.1.0.schema.json | Done |
| Threat model | docs/security/THREAT_MODEL.md | Done |
| Dependency assessment | docs/DEPENDENCY_ASSESSMENT.md | Done |
| Roadmap | ROADMAP.md | Done |

## Phase 1 — vertical slice

| Capability | Status | Verified by |
|---|---|---|
| Repo URL → hardened clone | Done | `tests/test_ingest.py`, network test |
| Local directory and git-ref scans | Done | `test_open_local_*`, `test_export_ref_*` |
| pytest / unittest extraction | Done | `tests/test_python_extractor.py` |
| Jest / Vitest / node:test extraction | Done | `tests/test_js_extractor.py` |
| Source-linked evidence with classes | Done | `test_ids_are_unique_and_every_claim_is_source_linked` |
| Behaviour graph + bounded traversal | Done | `test_graph_*`, `test_neighbourhood_*` |
| BIR JSON export, deterministic | Done | `test_scan_is_deterministic` |
| Searchable catalogue (FTS5) | Done | `test_search_*`, `test_fts_query_*` |
| CLI: scan, search, explain, export, compare, serve, schema | Done (`serve` probed by hand 2026-12-13: `/` and `/atlas.json` 200, other paths 404) | `tests/test_cli.py` |
| Markdown and HTML export | Done | `test_markdown_*`, `test_html_escapes_script_breakout` |
| Version comparison | Done | `test_compare_*`, `test_compare_two_git_refs` |
| Real example repos | Done | `examples/`, `benchmarks/labels.json` |

## Phase 2 (started) — behavioural pull-request review

| Capability | Status | Verified by |
|---|---|---|
| `review` against the merge-base, rules GS101–GS108 | Done | `tests/test_review.py` (mutation-checked: merge-base, focus rule, escaping, subject resolution) |
| Changed file → scenario mapping (Python modules, relative JS/TS imports) | Done, heuristic | `test_subject_files`, `test_is_product_source` |
| Markdown / JSON / SARIF 2.1.0 / annotation output | Done | `test_cli_review_*`, `test_annotations_cannot_inject_*`, `test_markdown_is_capped` |
| Composite GitHub Action | Done; verified on GitHub 2026-12-13 with a throwaway PR (run 49101494628): comment posted, updated in place on re-run, GS105 annotation on the focused line, job failed in the policy step | `action.yml`, `.github/workflows/behaviour-review.yml` |

## Agent access

| Capability | Status | Verified by |
|---|---|---|
| MCP server, five read-only tools (`gitscenario mcp`) | Done | `tests/test_mcp_server.py`, including a real in-memory MCP client session (mutation-checked: path validation, segment-only prefixes, reload, error reporting) |
| Project website and logo (`site/`) | Live at https://gitscenario.github.io/ (built from this repository by gitscenario/gitscenario.github.io; the project Pages copy at mqfarooqi1.github.io/gitscenario/ stays up) | checked in a browser at 1400 px and 375 px |
| In-browser scan of any public repository (`/<owner>/<repo>`) | Done | `tests/test_web.py`; `web-wheels` workflow compares Pyodide and native scenario ids; pallets/click (2,114) and colinhacks/zod (2,756) matched `gitscenario scan` exactly in a browser on 2026-12-14 |

## Verification at this point

- `pytest`: 149 passed, 2 skipped (network test opt-in; symlink test skipped on Windows
  without privileges; count as of the MCP server addition, 2026-12-13). The network test passed when run with `GITSCENARIO_NETWORK_TESTS=1`.
- `ruff check`, `ruff format --check`: clean. `mypy --strict` on `src/`: clean (19 files).
- Benchmarks: see docs/research/BENCHMARKS.md.
- CI workflow (`.github/workflows/ci.yml`) passed on all 6 jobs for ed8a3f5.

## Known limitations

- Tests whose names, tables or callbacks are computed at run time are recorded with
  uncertainties, not resolved.
- Fixture linking is by name within the file and the nearest `conftest.py`; pytest plugin
  fixtures and `conftest` chains above the nearest one are not resolved.
- Vitest's formatting of non-primitive `$name` values in `.each` titles is not verified.
- `serve` has no automated test.
- Search ORs query tokens and ranks with bm25; when no scenario contains every term, a rare
  term can outrank a common one (e.g. `invalid` matching `InvalidQuantityError`).
- No per-file parse timeout.
- Accuracy is measured only on the three bundled examples (26 scenarios).
- Only public GitHub repositories can be cloned; no other hosts or authentication.
- `review` attributes re-exported symbols to the package `__init__`, so a changed module
  reached only through a re-export shows as unmapped (GS106).
