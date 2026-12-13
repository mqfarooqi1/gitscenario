# ADR 0005 — Explicit evidence classes on every claim

Status: accepted (2026-12-13)

## Context

The value of a behaviour model depends on knowing how each statement is known. A test's
assertion is not proof the software behaves that way; a call found by static analysis is not
proof it happens; an AI summary is not a fact.

## Decision

Every claim carries one of: `observed`, `test_specified`, `documented`,
`statically_inferred`, `hypothetical`, `unknown`, plus a source span with a content hash and
the extractor rule that produced it. 0.1 emits only `test_specified` and
`statically_inferred`.

## Consequences

- Consumers can filter or weight claims by how they are known.
- Reports must state that `test_specified` is not runtime behaviour; the Markdown and HTML
  outputs do.
- Adding AI features later cannot blur the line: their output is `hypothetical` by definition.
