# ADR 0007 — A single self-contained HTML viewer

Status: accepted (2026-12-13)

## Context

Users need to explore an atlas visually, offline, and share it as a file. A web framework
build pipeline would add a Node toolchain to a Python project.

## Decision

Ship one HTML file with inline CSS and vanilla JavaScript. The atlas JSON is embedded with
`<`, `>`, `&`, U+2028 and U+2029 escaped; all rendering uses `textContent`; a CSP meta tag
blocks every network load. `gitscenario serve` serves it on localhost only by default.

## Consequences

- Opens from disk with no server and no network.
- Large atlases make large HTML files; acceptable at measured sizes.
- The CSP must allow inline script, so escaping and `textContent` are the primary XSS controls
  (tested with a `</script>` payload).
