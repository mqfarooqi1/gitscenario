# Roadmap

Phases describe intent, not dates. Each item ships only with tests and measured results.

## Phase 1 — vertical slice (this release, 0.1)

Done: static extraction for pytest, unittest, Jest, Vitest; BIR 0.1.0 with JSON Schema;
hardened ingestion; search; explain; export (JSON, Markdown, HTML); compare between refs;
localhost viewer. See [docs/IMPLEMENTATION_STATUS.md](docs/IMPLEMENTATION_STATUS.md).

## Phase 2 — depth and trust

- Labelled accuracy samples from real repositories; publish precision/recall per framework.
- Per-file parse timeouts; memory measurement on large monorepos.
- Resolve more data-driven tests statically (module-level constant tables, simple loops).
- `documented` evidence: link scenarios to docstrings and README examples (doctest, code
  blocks), clearly separated from test-specified claims.
- Mocha/Chai and node:test depth; Playwright/Cypress end-to-end test titles.
- `compare` output as a CI annotation / PR comment (opt-in, user-run).

## Phase 3 — more ecosystems

- Adapters for Go (`testing`), Rust (`#[test]`), Java (JUnit 5), Ruby (RSpec), C# (xUnit),
  each as a plugin package using the adapter interface.

## Phase 4 — observed behaviour (opt-in, sandboxed)

- Optional runner that executes a repository's tests **in an isolated sandbox the user
  provides** and records `observed` evidence (pass/fail per scenario, actual values where
  frameworks report them). Never on by default; never on a hosted service without isolation.

## Phase 5 — optional AI assistance

- Optional LLM layer for summaries and questions, with every generated sentence labelled
  `hypothetical` and linked to the evidence it used. Off by default; bring-your-own key;
  explicit consent before any code leaves the machine.

## Not planned

- Star counts, download figures or comparison claims without published measurements.
