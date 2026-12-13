# ADR 0002 — Tree-sitter for JavaScript and TypeScript

Status: accepted (2026-12-13)

## Context

JS/TS test files must be parsed from Python without running Node or any project tooling.
Files may be JS, TS or TSX, may use syntax newer than any one parser, and may contain errors.

## Decision

Use the `tree-sitter` Python bindings with the official JavaScript and TypeScript/TSX
grammars. Choose the grammar by file extension. Treat `ERROR`/`MISSING` nodes as a
`partial-parse` diagnostic and keep extracting from the rest of the tree.

## Consequences

- No Node.js runtime, no `node_modules`, no execution of config files (jest.config.js,
  vitest.config.ts).
- Framework is inferred from imports and `package.json` dependency names, not from config.
- Error-tolerant parsing means some scenarios in broken regions can be missed; this is
  reported as a diagnostic.
- Grammar and runtime versions must stay ABI-compatible; CI installs the latest releases.
