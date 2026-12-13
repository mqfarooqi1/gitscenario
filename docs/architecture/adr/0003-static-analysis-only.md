# ADR 0003 — Static analysis only; never execute repository code

Status: accepted (2026-12-13)

## Context

Test runners can list tests exactly (`pytest --collect-only`, `jest --listTests`), but
collection imports the repository's modules and conftest files, runs plugins and may run
arbitrary code. The brief requires that third-party code is never executed by the initial
product.

## Decision

GitScenario parses source text only. It never imports, executes, builds, installs or collects
tests from a scanned repository.

## Consequences

- Safe to point at any public repository.
- Some tests cannot be resolved statically (names computed at run time, tables built by
  functions, tests generated in loops). These become explicit `Uncertainty` records rather
  than guesses.
- No `observed` evidence exists in 0.1. A future, opt-in sandboxed runner (ROADMAP Phase 4)
  is the only path to it, and its evidence will be labelled as such.
