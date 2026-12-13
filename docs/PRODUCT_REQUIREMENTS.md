# Product requirements — GitScenario 0.1 (Phase 1)

## Problem

To learn what a codebase does, people read code, READMEs and, increasingly, LLM-written
summaries. Code shows *how*, not *what is supposed to happen*; READMEs drift; LLM summaries
can be wrong without saying so. Test suites already contain precise statements of intended
behaviour (inputs, expected outputs, expected failures), but they are scattered across files
and frameworks and are hard to browse as behaviour.

## Users

- **Newcomers and reviewers** who need to know what a library promises before reading it.
- **Maintainers** who want to see which behaviours a release added, removed or changed.
- **Tooling and agents** that need machine-readable, citable behaviour facts.

## Goals for 0.1

1. Scan a public GitHub URL or a local directory and extract test scenarios from pytest,
   unittest, Jest and Vitest (plus node:test and describe/it-compatible suites).
2. Model each scenario: title, suite, inputs, preconditions, actions, assertions, expected
   failures, subjects under test, status (skip/xfail/todo/only/conditional).
3. Link every claim to a file, line range and content hash at a commit, with an evidence class.
4. Record what could not be resolved as explicit uncertainties.
5. Write a versioned BIR JSON document, a searchable index, a self-contained HTML viewer and a
   Markdown report.
6. CLI: `scan`, `search`, `explain`, `export`, `compare`, `serve`, `schema`.
7. Work offline for local repos, with no API key and no LLM.

## Non-goals for 0.1

- Executing tests, measuring coverage, or observing runtime behaviour.
- Private repositories or authenticated cloning.
- A hosted service or user accounts.
- Languages other than Python and JavaScript/TypeScript.
- LLM-generated summaries.

## Functional requirements

| ID | Requirement | Status |
|---|---|---|
| F1 | Accept only `https://github.com/<owner>/<repo>[/tree/<ref>]` remote URLs. | Done |
| F2 | Clone shallowly with hooks, submodules, LFS, credentials and redirects disabled. | Done |
| F3 | Extract pytest functions, classes, parametrisation (ids as pytest generates them), marks, fixtures. | Done |
| F4 | Extract unittest `TestCase` methods, `assert*` calls, `setUp`. | Done |
| F5 | Extract Jest/Vitest `describe/it/test`, modifiers, `.each` tables, hooks, `expect` chains, `assert.*`. | Done |
| F6 | Evidence class and source span on every assertion, exception and scenario. | Done |
| F7 | Uncertainties for dynamic names, generated tests, unresolved callbacks, implicit outcomes. | Done |
| F8 | Deterministic output: same commit → same ids and content hash. | Done |
| F9 | Full-text search with ranking. | Done |
| F10 | Compare two refs or two atlases: added, removed, changed, uncertain matches. | Done |
| F11 | Self-contained, escaped HTML viewer; localhost server. | Done |
| F12 | Published JSON Schema for BIR. | Done |

## Quality requirements

- No repository code is executed (security, see threat model).
- Scans of small and medium repos finish in seconds; measured numbers in
  `docs/research/BENCHMARKS.md`.
- Every module has unit tests; an end-to-end CLI test; a network test behind an opt-in flag.

## Success measures (to be measured, not assumed)

- Precision/recall of scenario identity on labelled samples from real repositories.
- Share of scenarios with at least one assertion or expected failure.
- Share of scenarios carrying an uncertainty (lower is better only if accuracy holds).
- Scan time per 1,000 scenarios.
