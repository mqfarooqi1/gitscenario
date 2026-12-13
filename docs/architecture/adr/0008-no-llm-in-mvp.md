# ADR 0008 — No LLM in the MVP

Status: accepted (2026-12-13)

## Context

The brief requires the MVP to work without an API key and forbids sending private source code
to third-party AI providers without explicit consent. LLM output also cannot be verified as
behaviour.

## Decision

0.1 contains no LLM calls and no network calls other than the clone the user requests.

## Consequences

- Fully offline for local repositories; deterministic output.
- Titles and descriptions come from test names, docstrings and `.each` formatting only.
- A later optional layer (ROADMAP Phase 5) must be opt-in, bring-your-own-key, consented per
  use, and label all output `hypothetical` with links to its evidence.
