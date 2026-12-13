# GitScenario

**Don't just read the code. Explore its behaviour.**

GitScenario turns a repository's test suite into a *behavioural atlas*: a
searchable, evidence-backed, machine-readable model of what the software is
specified to do. Every scenario links to the exact source lines that support
it, and every claim says how strong its evidence is.

> **Status: pre-alpha (0.1.0.dev0).** The Phase 1 vertical slice works end to
> end. See [`docs/IMPLEMENTATION_STATUS.md`](docs/IMPLEMENTATION_STATUS.md) for
> what is done, what is partial and what is only planned.

```text
repository URL ──► test scenarios ──► behavioural model (BIR) ──► explore evidence ──► export
```

## What it does today

- **Scans** a local directory or a public GitHub URL. Remote repositories are
  shallow-cloned with hooks, submodules, symlinks and credential helpers
  disabled. **No repository code is ever executed.**
- **Extracts scenarios** deterministically (no LLM, no API key, no network for
  local repositories) from:
  - **Python:** pytest and unittest. This covers parametrize (stacked and
    `pytest.param`), marks, fixtures, `pytest.raises`, `assertRaises`,
    unittest and mock assertions.
  - **JavaScript / TypeScript:** Jest and Vitest, plus any describe/it-compatible
    framework. This covers `describe` nesting, `.each` tables,
    `.skip`/`.only`/`.todo`, hooks, `expect` chains with
    `not`/`resolves`/`rejects`, and Node/Chai `assert`.
- **Records evidence** for each scenario: inputs, preconditions, expected
  outcomes, expected failures, the functions it exercises (resolved through
  imports), and source spans content-addressed with SHA-256.
- **Says what it does not know.** Dynamic parametrisation, computed test names,
  assertions in loops or helpers, and tests with no explicit assertion are
  reported as *unresolved*. They are not guessed.
- **Searches** offline with SQLite FTS5.
- **Exports** JSON (the open [BIR specification](docs/specifications/BIR.md)),
  Markdown, and a single-file interactive HTML viewer you can share or host
  statically.
- **Compares** test-specified behaviour between two git refs or two atlases. It
  reports added, removed and changed scenarios, gained or lost error cases, and
  flags uncertain matches explicitly.

## Evidence classes

| Class | Meaning | Produced today |
|---|---|---|
| `observed` | recorded by a real execution | no (roadmap Phase 4: opt-in sandboxed runner) |
| `test_specified` | asserted in test code, not necessarily executed | **yes** |
| `documented` | stated in docs or specifications | no (Phase 2) |
| `statically_inferred` | derived by a named static technique | **yes** (call targets) |
| `hypothetical` | proposed by an AI model or counterfactual | never presented as fact |
| `unknown` | provenance could not be determined | reserved (what cannot be resolved is recorded as an *uncertainty* on the scenario instead) |

A test-specified scenario tells you what the tests *claim*. It does not tell you
that the claim holds today. GitScenario never presents it as runtime truth.

## Install and run

Requires Python 3.12+ and git.

```bash
git clone https://github.com/mqfarooqi1/gitscenario && cd gitscenario
python -m venv .venv && . .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"

gitscenario scan examples/python-cart            # or: gitscenario scan https://github.com/<owner>/<repo>
gitscenario search "unknown coupon"
gitscenario explain sc_xxxxxxxx                  # id or a unique prefix
gitscenario serve                                 # http://127.0.0.1:8765
gitscenario export --format markdown -o atlas.md
gitscenario compare v1.0.0 HEAD --repo path/to/repo
gitscenario schema -o bir.schema.json
```

Outputs go to `.gitscenario/`: `atlas.json` (the BIR document), `atlas.db`
(search index), `atlas.html` (viewer) and `atlas.md` (report).

## Project layout

```text
src/gitscenario/
  bir/          BIR models, canonical JSON, stable ids, migrations
  extractors/   adapter interface + Python (ast) and JS/TS (Tree-sitter) adapters
  ingest.py     URL validation, hardened clone, bounded file walk
  atlas.py      scan orchestration and behaviour graph
  store.py      SQLite FTS5 search
  compare.py    behavioural comparison between revisions
  export.py     Markdown / HTML exports;  viewer.html  single-file viewer
  cli.py        command-line interface
docs/           competitive analysis, PRD, architecture, ADRs, BIR spec, threat model
examples/       small repositories with known behaviour (also test fixtures)
benchmarks/     labelled extraction benchmark and real-repository timing
tests/          unit, integration and end-to-end tests
```

## Documentation

- [Competitive analysis](docs/COMPETITIVE_ANALYSIS.md)
- [Product requirements](docs/PRODUCT_REQUIREMENTS.md)
- [Architecture](docs/architecture/ARCHITECTURE.md) and [ADRs](docs/architecture/adr/)
- [Writing an extractor adapter](docs/architecture/ADAPTERS.md)
- [BIR specification](docs/specifications/BIR.md)
- [Threat model](docs/security/THREAT_MODEL.md) · [Security policy](SECURITY.md)
- [Dependency assessment](docs/DEPENDENCY_ASSESSMENT.md)
- [Benchmarks](docs/research/BENCHMARKS.md)
- [Roadmap](ROADMAP.md) · [Implementation status](docs/IMPLEMENTATION_STATUS.md)

## Contributing

The repository is private while the first release takes shape. It will open to
outside contributions after that. [CONTRIBUTING.md](CONTRIBUTING.md) describes
how adapters and fixes will be accepted.

## Licence

Apache-2.0. See [LICENSE](LICENSE).
