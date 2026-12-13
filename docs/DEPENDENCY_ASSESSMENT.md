# Dependency assessment

Runtime dependencies as installed on 2026-12-13 (versions and licences read from installed
package metadata). All are permissive and compatible with Apache-2.0.

| Package | Version | Licence | Why | Risk notes |
|---|---|---|---|---|
| pydantic | 2.14.4 | MIT | BIR models, validation, JSON Schema generation. | Widely used; v2 API stable. |
| pydantic-core | 2.50.5 | MIT | Pydantic's compiled core. | Binary wheels; ships cp315 wheels. |
| annotated-types | 0.8.0 | MIT | Pydantic dependency. | Small. |
| typing-extensions | 4.16.0 | PSF-2.0 | Pydantic dependency. | Permissive. |
| typing-inspection | 0.4.5 | MIT | Pydantic dependency. | Small. |
| tree-sitter | 0.27.0 | MIT | Incremental parser runtime for JS/TS. | Binary wheels cp311–cp315. Parses untrusted input: keep updated. |
| tree-sitter-javascript | 0.25.0 | MIT | JavaScript grammar. | abi3 wheel. |
| tree-sitter-typescript | 0.23.2 | MIT | TypeScript and TSX grammars. | abi3 wheel; older release cadence than the runtime. |

Standard library only for: Python parsing (`ast`), SQLite FTS5 (`sqlite3`; FTS5 present in
SQLite 3.50.4 here), HTTP viewer (`http.server`), archives (`tarfile` with the `data` filter,
Python ≥ 3.12).

External binary: `git` (any recent version) for cloning and `git archive`.

Development: pytest, ruff, mypy (dev extra only; not shipped).

## Rejected or deferred

| Option | Decision | Reason |
|---|---|---|
| Graph database (Neo4j, Kuzu) | Deferred | Graph sizes in 0.1 fit in memory and in JSON; a server or embedded DB adds install weight. See ADR 0004. |
| LLM SDKs | Deferred | MVP must work without an API key; private code must not leave the machine. See ADR 0008. |
| Node.js-based JS parser (Babel, TS compiler) | Rejected | Would add a second runtime; Tree-sitter covers JS/TS/TSX from Python. See ADR 0002. |
| Executing tests (pytest --collect-only, jest --listTests) | Rejected for 0.1 | Collection imports repository code, which is code execution. See ADR 0003. |

## Policy

- Lower bounds only in `pyproject.toml`; CI tests the latest releases.
- Dependabot watches GitHub Actions; Python dependencies are reviewed manually at release.
