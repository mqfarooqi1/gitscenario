# Changelog

All notable changes are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow SemVer.

## [Unreleased]

### Added

- The website moved to https://gitscenario.github.io/: map a repository at
  `gitscenario.github.io/<owner>/<repo>`. The site repository rebuilds from this one.
- In-browser scanning: the website maps any public GitHub repository at
  `/<owner>/<repo>`, running the scanner in the visitor's browser with Pyodide
  (`gitscenario.web`, `site/app.html`, `site/worker.js`, ADR 0011).
- `web-wheels` workflow: builds the JavaScript and TypeScript grammars for Pyodide and
  checks the browser scan finds the same scenario ids as the native one.

### Fixed

- The HTML viewer showed no scenario details inside a sandboxed frame: updating the URL
  hash threw there. It is now optional, and the viewer uses no inline style attributes.
- The web page now loads the viewer as its own page and sends it the atlas by message, so
  a cached page can no longer disagree with a newer viewer.

## [0.1.0] — 2026-12-14

### Added

- Behavioural Intermediate Representation (BIR) 0.1.0: Pydantic models, canonical JSON,
  stable ids, content hash, version checks, published JSON Schema.
- Hardened ingestion: GitHub URL allow-list, shallow clone with hooks, submodules, LFS,
  credentials and redirects disabled; safe `git archive` extraction; bounded file walk.
- Python extractor (pytest, unittest): parametrisation with pytest-compatible ids, marks,
  fixtures and `setUp`, assertion classification, expected exceptions, uncertainties.
- JS/TS extractor (Jest, Vitest, node:test, describe/it-compatible): modifiers, `.each`
  tables, hooks, `expect` chains, `assert.*`, `rejects`, loop-generated test detection.
- Behaviour graph with typed, evidence-classed edges; bounded neighbourhood traversal.
- SQLite FTS5 search; Markdown, JSON and self-contained HTML export; localhost viewer.
- `compare` between two git refs or two atlases.
- CLI: `scan`, `search`, `explain`, `export`, `compare`, `review`, `serve`, `mcp`, `schema`.
- Benchmarks harness with hand-labelled examples.
- `review`: behavioural review of a change against its merge-base, with rules GS101–GS108,
  changed-file to scenario mapping, `--fail-on` policy (exit 3), and Markdown, JSON,
  SARIF 2.1.0 and GitHub annotation output.
- Composite GitHub Action (`action.yml`) that comments once per PR and updates it in place.
- `mcp`: MCP server with five read-only atlas tools for coding agents (optional extra
  `gitscenario[mcp]`).
- Project website (`site/`) with a contour-map logo, deployed by `.github/workflows/pages.yml`
  once the repository is public.

### Fixed during development (found by tests and measurement)

- `from . import x` resolved to `..x`.
- Clean local repositories reported as dirty on Git for Windows (system `core.autocrlf`
  was hidden from the status check).
- Quadratic source-segment lookup in large Python test files (click: 6.89 s → 0.72 s median).
- Line numbering drift in files containing form feeds or U+2028.
