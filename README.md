<p align="center">
  <img src="https://raw.githubusercontent.com/mqfarooqi1/gitscenario/main/site/logo.svg" alt="GitScenario logo: contour rings around a point" width="96" height="96">
</p>

<h1 align="center">GitScenario</h1>

<p align="center"><strong>Read what your tests promise.</strong></p>

<p align="center">
  <a href="#from-tests-to-an-atlas">How it works</a> ·
  <a href="#evidence-classes">Evidence</a> ·
  <a href="#behavioural-review-of-pull-requests">Pull request review</a> ·
  <a href="#try-it-on-any-repository">Try it</a> ·
  <a href="#install-and-run">Install</a> ·
  <a href="#use-it-from-coding-agents-mcp">Agents (MCP)</a> ·
  <a href="#safe-on-untrusted-code">Safety</a> ·
  <a href="https://mqfarooqi1.github.io/gitscenario/">Website</a>
</p>

GitScenario turns a repository's test suite into a *behavioural atlas*: a
searchable, evidence-backed, machine-readable model of what the software is
specified to do. Every scenario links to the exact source lines that support
it, and every claim says how strong its evidence is.

> **Status: alpha (0.1.0).** The Phase 1 vertical slice works end to
> end. See [`docs/IMPLEMENTATION_STATUS.md`](https://github.com/mqfarooqi1/gitscenario/blob/main/docs/IMPLEMENTATION_STATUS.md) for
> what is done, what is partial and what is only planned.

```text
repository URL ──► test scenarios ──► behavioural model (BIR) ──► explore evidence ──► export
```

## From tests to an atlas

1. **Scan** a local directory or a public GitHub URL. Python suites are read with `ast`,
   JavaScript and TypeScript suites with Tree-sitter.
2. **Model** each test as a scenario: inputs, fixtures, actions, assertions, expected
   errors and status, in an open JSON format with stable ids.
3. **Explore** the atlas: search it, open a scenario with its source evidence, browse the
   self-contained viewer, or compare two releases.
4. **Review** every pull request: see which specified behaviour was removed, weakened,
   disabled or focused, and which scenarios cover the changed code.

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
- **Exports** JSON (the open [BIR specification](https://github.com/mqfarooqi1/gitscenario/blob/main/docs/specifications/BIR.md)),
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

## Try it on any repository

Open **https://mqfarooqi1.github.io/gitscenario/** and paste a public GitHub repository,
or replace `github.com` with `mqfarooqi1.github.io/gitscenario` in any repository URL:

```text
https://github.com/pallets/click
https://mqfarooqi1.github.io/gitscenario/pallets/click
```

The scan runs in your browser with [Pyodide](https://pyodide.org/): the page downloads
only the test files from GitHub at one commit and runs the same scanner as the CLI. No
server sees the code, and nothing from the repository is run. GitHub allows 60
file-list requests an hour per network; the browser version reads up to 800 test files.

## Install and run

Requires Python 3.12+ and git.

```bash
pip install gitscenario            # add [mcp] for the MCP server
```

From source, for development:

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
gitscenario review origin/main HEAD             # behavioural review of a branch or PR
gitscenario schema -o bir.schema.json
```

Outputs go to `.gitscenario/`: `atlas.json` (the BIR document), `atlas.db`
(search index), `atlas.html` (viewer) and `atlas.md` (report).

## Behavioural review of pull requests

`gitscenario review BASE [HEAD]` compares the tests' behaviour at the merge-base with
the head of a change and reports findings with stable rule ids:

| Rule | Severity | Finding |
|---|---|---|
| GS101 | warning | scenario removed |
| GS102 | warning | scenario lost more assertions than it gained |
| GS103 | warning | expected error no longer expected |
| GS104 | warning | active scenario became skipped, xfail or todo |
| GS105 | error | focused test (`.only`, `fit`, `fdescribe`) |
| GS106 | notice | changed product file is not a resolved subject of any scenario |
| GS107 | notice | scenario paired with its old version by title similarity only |
| GS108 | notice | new scenario with no explicit assertion |

It writes PR-comment Markdown, JSON, SARIF 2.1.0 or GitHub annotations, and exits 3 when
a finding reaches `--fail-on` (default `error`). It also lists the existing scenarios that
exercise each changed file, so reviewers know which specified behaviour to re-read.

As a GitHub Action (static analysis only, safe on pull requests from forks):

```yaml
on: pull_request
permissions:
  contents: read
  pull-requests: write   # only for the PR comment
jobs:
  behaviour:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
        with:
          fetch-depth: 0          # the merge-base needs history
          persist-credentials: false
      - uses: mqfarooqi1/gitscenario@main
        with:
          fail-on: error          # error | warning | notice | never
```

The `sarif-file` output can be passed to `github/codeql-action/upload-sarif` to show
findings in code scanning.

## Use it from coding agents (MCP)

`gitscenario mcp` serves an atlas to any MCP client, so an agent can check which
behaviour the tests specify before it changes code:

```bash
pip install "gitscenario[mcp]"
gitscenario scan .                 # writes .gitscenario/atlas.json
gitscenario mcp --atlas .gitscenario
```

```json
{ "mcpServers": { "gitscenario": { "command": "gitscenario", "args": ["mcp", "--atlas", ".gitscenario"] } } }
```

| Tool | Answers |
|---|---|
| `atlas_summary` | which repository and commit, how many scenarios, assertions and expected errors |
| `search_scenarios` | scenarios matching words in titles, test names, docstrings and assertions |
| `get_scenario` | one scenario with inputs, assertions, expected errors and its source span |
| `scenarios_for_symbol` | scenarios whose tests call `pkg.mod.func`, `pkg.mod` or `func` |
| `scenarios_for_file` | scenarios in a test file, or that exercise a source file |

All tools are read-only. Results say they are test claims, not runtime facts.

## Safe on untrusted code

- Never imports, builds, installs or runs anything from the repository it reads.
- Clones with hooks, submodules, LFS and credential helpers disabled, and extracts
  revisions with `git archive` into a bounded tree with no links.
- Treats every file name, test title and docstring as hostile text in the viewer, the
  pull request comment and the annotations.
- Makes no network or language-model calls while scanning.

Details: [threat model](https://github.com/mqfarooqi1/gitscenario/blob/main/docs/security/THREAT_MODEL.md).

## Project layout

```text
src/gitscenario/
  bir/          BIR models, canonical JSON, stable ids, migrations
  extractors/   adapter interface + Python (ast) and JS/TS (Tree-sitter) adapters
  ingest.py     URL validation, hardened clone, bounded file walk
  atlas.py      scan orchestration and behaviour graph
  store.py      SQLite FTS5 search
  compare.py    behavioural comparison between revisions
  review.py     pull-request review: merge-base diff, rules, subject mapping
  review_report.py  PR comment, JSON, SARIF and annotation output
  mcp_server.py MCP server: read-only atlas tools for coding agents
  web.py        file choice and scanning for the in-browser version (no network)
  export.py     Markdown / HTML exports;  viewer.html  single-file viewer
  cli.py        command-line interface
docs/           competitive analysis, PRD, architecture, ADRs, BIR spec, threat model
examples/       small repositories with known behaviour (also test fixtures)
benchmarks/     labelled extraction benchmark and real-repository timing
site/           project website (GitHub Pages) and logo
action.yml      composite GitHub Action for pull request review
tests/          unit, integration and end-to-end tests
```

## Documentation

- [Competitive analysis](https://github.com/mqfarooqi1/gitscenario/blob/main/docs/COMPETITIVE_ANALYSIS.md)
- [Product requirements](https://github.com/mqfarooqi1/gitscenario/blob/main/docs/PRODUCT_REQUIREMENTS.md)
- [Architecture](https://github.com/mqfarooqi1/gitscenario/blob/main/docs/architecture/ARCHITECTURE.md) and [ADRs](https://github.com/mqfarooqi1/gitscenario/blob/main/docs/architecture/adr/)
- [Writing an extractor adapter](https://github.com/mqfarooqi1/gitscenario/blob/main/docs/architecture/ADAPTERS.md)
- [BIR specification](https://github.com/mqfarooqi1/gitscenario/blob/main/docs/specifications/BIR.md)
- [Threat model](https://github.com/mqfarooqi1/gitscenario/blob/main/docs/security/THREAT_MODEL.md) · [Security policy](https://github.com/mqfarooqi1/gitscenario/blob/main/SECURITY.md)
- [Dependency assessment](https://github.com/mqfarooqi1/gitscenario/blob/main/docs/DEPENDENCY_ASSESSMENT.md)
- [Benchmarks](https://github.com/mqfarooqi1/gitscenario/blob/main/docs/research/BENCHMARKS.md)
- [Roadmap](https://github.com/mqfarooqi1/gitscenario/blob/main/ROADMAP.md) · [Implementation status](https://github.com/mqfarooqi1/gitscenario/blob/main/docs/IMPLEMENTATION_STATUS.md)

## Contributing

The repository is private while the first release takes shape. It will open to
outside contributions after that. [CONTRIBUTING.md](https://github.com/mqfarooqi1/gitscenario/blob/main/CONTRIBUTING.md) describes
how adapters and fixes will be accepted.

## Licence

Apache-2.0. See [LICENSE](https://github.com/mqfarooqi1/gitscenario/blob/main/LICENSE).
