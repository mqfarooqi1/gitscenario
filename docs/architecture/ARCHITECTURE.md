# Architecture

## Pipeline

```
repo URL or path
   │  ingest.py      parse + validate target; hardened shallow clone or local open;
   │                 git archive for refs; walk files (no symlinks, size/count budgets)
   ▼
source files (untrusted bytes)
   │  extractors/    python-ast (pytest, unittest) · js-tree-sitter (Jest, Vitest,
   │                 node:test, mocha-style) — pure parsing, never import or execute
   ▼
Scenario[] + Precondition[] + Diagnostic[]
   │  atlas.py       fixture linking (same file, then nearest conftest), stable sort,
   │                 duplicate-identity detection, stats, behaviour graph, seal (hash)
   ▼
Atlas (BIR 0.1.0, Pydantic)
   ├─ atlas.json     canonical JSON (bir/canonical.py)
   ├─ atlas.db       SQLite FTS5 index (store.py)
   ├─ atlas.html     self-contained viewer (export.py + viewer.html)
   └─ atlas.md       Markdown report
         │
         ├─ cli.py search / explain / export / serve
         └─ compare.py  two atlases → added / removed / changed scenarios
```

## Modules

| Module | Responsibility | Depends on |
|---|---|---|
| `bir/models.py` | The Behavioural Intermediate Representation: Pydantic models, `extra="forbid"`. | pydantic |
| `bir/canonical.py` | Stable ids, spans, evidence refs, canonical JSON, content hash, version migration. | models |
| `ingest.py` | URL validation, hardened git, safe untar, bounded file walk. | git (subprocess, argument arrays) |
| `extractors/base.py` | `Extractor` protocol, registry, entry-point plugins. | bir |
| `extractors/python_tests.py` | `ast`-based extraction for pytest and unittest. | stdlib `ast` |
| `extractors/js_tests.py` | Tree-sitter extraction for JS/TS/TSX test files. | tree-sitter + grammars |
| `atlas.py` | Orchestrates a scan; builds the graph; bounded neighbourhood traversal. | all of the above |
| `store.py` | FTS5 index and safe query construction. | sqlite3 |
| `compare.py` | Scenario matching and diffing between two atlases. | bir |
| `export.py`, `viewer.html` | Markdown, JSON, and escaped single-file HTML. | bir |
| `cli.py` | Commands, exit codes, local-only HTTP viewer. | everything |

## Design rules

- **No execution.** Repository code is parsed, never imported, run, built or installed.
  This is the main security property (see `docs/security/THREAT_MODEL.md`).
- **Evidence first.** Extractors emit claims only with a `SourceSpan`; the graph records the
  method and evidence class of every edge.
- **Determinism.** Same input commit → byte-identical `atlas.json` (stable ids, stable sort,
  canonical JSON; the timestamp is excluded from the content hash).
- **Uncertainty is data.** Anything not resolvable statically (dynamic names, loops that
  generate tests, data-driven parametrisation) becomes an `Uncertainty` on the scenario.
- **Bounded work.** File count, file size, total bytes, clone timeout, parametrisation
  explosion (256), and graph traversal size are all capped.

## Data flow invariants

1. `Scenario.id` depends on language, file, qualified name and parameter id only.
2. `EvidenceRef.id` depends on the span content hash, so an edited line yields a new id.
3. `Atlas.content_hash` covers everything except `generated_at` and itself.
4. `SourceInfo.location` is a GitHub URL or a bare directory name, never an absolute local path.

## Extension points

Extractors register through the `gitscenario.extractors` entry-point group. See
[ADAPTERS.md](ADAPTERS.md).
