# ADR 0004 — SQLite FTS5 for search, JSON for the graph

Status: accepted (2026-12-13)

## Context

Users need ranked search over scenarios and a navigable graph. Graph databases (Neo4j,
embedded Kuzu-style stores) were considered.

## Decision

Store the canonical atlas as JSON. Build a SQLite FTS5 index (`atlas.db`) for search with
weighted bm25 ranking. Keep the behaviour graph inside the atlas and traverse it in memory
with a bounded breadth-first search.

## Consequences

- Zero extra services or native dependencies beyond the Python standard library.
- The measured largest graph (click: 2114 scenarios) fits comfortably in memory.
- If graphs outgrow memory, a graph store can be added behind the same BIR without changing
  the format.
- Query strings never reach FTS5 syntax unescaped (each token quoted and prefix-matched).
