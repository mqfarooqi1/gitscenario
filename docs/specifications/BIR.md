# Behavioural Intermediate Representation (BIR) 0.1.0

BIR is the JSON document GitScenario writes as `atlas.json`. The normative schema is
[`schemas/bir-0.1.0.schema.json`](../../schemas/bir-0.1.0.schema.json) (JSON Schema 2020-12),
generated from the Pydantic models in `src/gitscenario/bir/models.py`; a test fails if the
committed schema and the models disagree. This page explains the semantics the schema cannot.

## Versioning

- `bir_version` is SemVer. A reader accepts documents with the **same major** version and a
  minor/patch **not newer** than its own; anything else is refused with `SchemaVersionError`.
- Older minor versions are upgraded by registered migrations (`bir/canonical.py`, `MIGRATIONS`).
- Unknown fields are rejected (`extra="forbid"`): silent loss of meaning is worse than an error.

## Evidence classes

| Class | Meaning | Emitted by 0.1.0 |
|---|---|---|
| `observed` | Seen while the software ran. | Never (no code is executed). |
| `test_specified` | Stated by a test: an assertion, an expected exception, a parameter row. | Yes |
| `documented` | Stated in documentation or docstrings. | Reserved |
| `statically_inferred` | Derived by analysis, e.g. "this test calls `cart.pricing.line_total`". | Yes (CALLS edges, subjects) |
| `hypothetical` | A model's or user's guess. Must never be shown as fact. | Reserved |
| `unknown` | Provenance could not be determined. | Reserved |

`test_specified` means *the test says so*. It does **not** mean the software behaves that
way: the test may be skipped, failing, or never run. Consumers must not present it as runtime
behaviour.

## Core objects

- **SourceSpan** `{path, start_line, end_line, sha256, snippet, truncated}` — `path` is
  repository-relative POSIX; lines are 1-based inclusive; `sha256` covers the full span text
  even when `snippet` is truncated at 4000 characters.
- **EvidenceRef** `{id, evidence_class, span, method, commit}` — `method` names the extractor
  rule (e.g. `python-ast:assert`).
- **Scenario** — one runnable test case: a function, a method, or one parametrised row.
  Fields: `id`, `language`, `framework`, `file`, `qualname`, `suite[]`, `title`, `param_id`,
  `inputs[]`, `preconditions[]`, `actions[]`, `assertions[]`, `exceptions[]`, `subjects[]`,
  `status`, `uncertainties[]`, `evidence`.
- **Assertion** `{kind, actual, operator, expected, negated, evidence}` with `kind` one of
  equality, comparison, identity, membership, type, truthiness, approx, exception, call,
  snapshot, other.
- **ExceptionExpectation** `{exception, match, mechanism, evidence}` — e.g. `pytest.raises`,
  `assertRaisesRegex`, `toThrow`, `rejects.toThrow`.
- **Uncertainty** `{code, message, path, line}` — codes in 0.1.0: `implicit-outcome`,
  `assert-in-loop`, `nested-def`, `dynamic-call`, `property-based`, `param-dynamic`,
  `param-ids-dynamic`, `param-marks`, `param-explosion`, `dynamic-name`, `callback-unresolved`,
  `each-dynamic`, `each-describe`, `generated-in-loop`.
- **BehaviourGraph** — nodes (`Scenario`, `Test`, `File`, `Assertion`, `Exception`,
  `Function`, `Fixture`) and edges (`VALIDATES`, `DEFINED_IN`, `ASSERTS`, `EXPECTS`, `CALLS`,
  `DEPENDS_ON`), each edge with `method` and `evidence_class`.
- **Atlas** — `bir_version`, `generator`, `generated_at`, `source`, `scenarios`, `graph`,
  `diagnostics`, `stats`, `content_hash`.

## Identifiers

`<prefix>_` + the first 16 hex characters of SHA-256 over the structural parts joined by
U+001F. Prefixes: `sc` scenario, `ev` evidence, `as` assertion, `ex` exception. Scenario ids
use `(language, file, qualname, param_id)`, so they survive edits to a test's body but change
when a test is renamed or moved; `compare` handles that case with flagged, uncertain matches.

## Canonical form and hash

Canonical JSON: keys sorted, separators `,` and `:`, UTF-8, NaN/Infinity refused.
`content_hash` = SHA-256 of the canonical JSON of the atlas with `generated_at` and
`content_hash` removed.

## Privacy

`source.location` is the public GitHub URL for remote scans and only the directory name for
local scans. Absolute local paths are never written.
