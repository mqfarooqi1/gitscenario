# Writing an extractor adapter

An adapter turns one source file into BIR scenarios. Adding an ecosystem (Go, Rust, Java,
Ruby...) means writing one adapter; the scan engine, store, viewer and comparison need no
changes.

## Contract

```python
from gitscenario.extractors import Extractor, FileResult, RepoContext

class GoTestExtractor:
    name = "go-tree-sitter"          # stable; appears in EvidenceRef.method prefixes

    def accepts(self, rel_path: str) -> bool:
        return rel_path.endswith("_test.go")

    def extract(self, rel_path: str, text: str, ctx: RepoContext) -> FileResult:
        ...
```

Rules every adapter must follow:

1. **Never execute, import, build or install** anything from the repository. Parse text only.
2. **Never raise** on malformed input. Return a `Diagnostic` (`parse-error`, `partial-parse`)
   and whatever could be extracted.
3. **Every claim carries evidence**: build spans with `make_span` and evidence with
   `make_evidence`; use `EvidenceClass.TEST_SPECIFIED` for what the test states and
   `STATICALLY_INFERRED` for what you derived (call targets, subjects).
4. **Do not guess.** If a name, parameter table or callback cannot be resolved statically,
   add an `Uncertainty` with a stable kebab-case `code` and keep the scenario.
5. **Stable ids**: `stable_id("sc", language, rel_path, qualname, param_id)`. Never include
   line numbers or body text in a scenario id.
6. **Bounded output**: cap expansion of data-driven tests (the built-ins use 256 rows) and
   report the cap as an uncertainty.
7. Set `FileResult.is_test_file` when the file is a test file, even if it yields no scenarios.
8. Return reusable setup (fixtures) in `FileResult.fixtures`; the engine links them by name.

## Registering

In-process: `gitscenario.extractors.register(GoTestExtractor())`.

As a plugin package, in its `pyproject.toml`:

```toml
[project.entry-points."gitscenario.extractors"]
go = "gitscenario_go:GoTestExtractor"
```

Plugins are loaded only from installed packages: a scanned repository can never register an
extractor. Installing a plugin is a trust decision equal to installing any Python package.

## Testing an adapter

Copy the style of `tests/test_python_extractor.py`: small inline sources, exact expected
assertions, a malformed-input case, and an uncertainty case. Add a labelled example under
`examples/` and rows in `benchmarks/labels.json` so precision and recall are measured.
