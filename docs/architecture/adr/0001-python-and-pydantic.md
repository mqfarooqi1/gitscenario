# ADR 0001 — Python and Pydantic for the core

Status: accepted (2026-12-13)

## Context

The core needs a typed data model with validation and a published schema, parsers for Python
and JavaScript/TypeScript tests, a CLI, and an easy install for developers.

## Decision

Python ≥ 3.12 with Pydantic v2 for the BIR models. Python's own `ast` parses Python tests with
exact fidelity; Pydantic generates the JSON Schema from the same models that validate input,
so the schema cannot drift from the code (a test enforces equality).

## Consequences

- One runtime; `pip install` is the whole setup.
- Python 3.12 is the floor because `tarfile` extraction filters are needed for safe
  `git archive` handling.
- Performance is adequate for the measured repositories (see BENCHMARKS.md); a hot spot was
  found and fixed by profiling, not by changing language.
