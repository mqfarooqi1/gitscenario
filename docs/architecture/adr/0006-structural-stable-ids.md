# ADR 0006 — Structural, content-addressed identifiers

Status: accepted (2026-12-13)

## Context

Scenarios must be referable across scans (links, comparisons, citations) and atlases must be
reproducible.

## Decision

Scenario ids hash `(language, file, qualname, param_id)`; evidence ids hash the span content.
Parts are joined with U+001F so concatenation cannot collide. Output is sorted stably and
serialised canonically; the content hash excludes the generation timestamp.

## Consequences

- Editing a test body keeps its scenario id; the diff shows as changed assertions.
- Renaming or moving a test changes its id; `compare` pairs such scenarios by title similarity
  (≥ 0.85) and flags the match as uncertain.
- Two identical scans produce identical `content_hash` (tested).
