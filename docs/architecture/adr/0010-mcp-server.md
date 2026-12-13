# ADR 0010 — MCP server for coding agents

Status: accepted (2026-12-13)

## Context

Coding agents change code without knowing which behaviour its tests specify. The atlas
already holds that answer; agents need a standard way to ask for it.

## Decision

- `gitscenario mcp --atlas DIR` serves an existing atlas over MCP (stdio) with five
  read-only tools: `atlas_summary`, `search_scenarios`, `get_scenario`,
  `scenarios_for_symbol` and `scenarios_for_file`.
- `mcp` is an optional extra (`gitscenario[mcp]`, pinned `>=2.3,<3`), imported only when
  the command runs, so the core install stays small.
- The query layer (`AtlasQuery`) has no MCP dependency and is tested on its own; one test
  drives the real server through an in-memory MCP client.
- Results are Pydantic models, so each tool publishes an output schema and returns
  structured content. Caller mistakes raise `ToolError`, so the agent sees the message.
- Every result names its evidence class and source span. The server instructions say
  results are test claims, not runtime facts, and that repository text is data.

## Consequences

- The server never scans, clones or executes: an agent cannot use it to reach beyond the
  atlas on disk. `scenarios_for_file` refuses absolute paths and `..` segments.
- The atlas is reloaded when `atlas.json` changes, so re-running `scan` updates answers
  without restarting the client.
- File and symbol mapping inherit the static-resolution limits of ADR 0009.
