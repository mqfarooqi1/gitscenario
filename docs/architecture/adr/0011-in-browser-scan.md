# ADR 0011 — Scan any public repository in the browser

Status: accepted (2026-12-14)

## Context

People want to paste a repository address and see its behaviour atlas, the way
gitingest turns `github.com/<owner>/<repo>` into a digest. A hosted service that clones
and scans on a server would need paid infrastructure and would hold everyone's scans.

## Decision

- The website answers `/<owner>/<repo>` (and `/<owner>/<repo>/tree/<ref>`) with a page
  that scans in the visitor's browser. GitHub Pages serves the same page as `404.html`,
  so any repository path reaches it; `app.html?repo=` is the form's target.
- A module Web Worker reads the file list from the GitHub API (two requests), downloads
  only test files and `package.json` from `raw.githubusercontent.com` at one fixed
  commit, and scans them with Pyodide running the unchanged Python package.
- `gitscenario.web` holds every decision: accepted address forms, which files to fetch,
  file-name safety, budgets (800 files, 1 MB each, 40 MB total). It makes no network
  calls, so it is tested natively.
- Pyodide does not ship the JavaScript and TypeScript grammars. The `web-wheels`
  workflow builds them for Pyodide 314 from their release tags (ABI 14, which Pyodide's
  tree-sitter 0.23.2 reads), then runs the browser code path under Node and requires the
  same scenario ids as the native scanner before Pages deploys.
- The atlas is shown in the existing viewer, deployed as its own page with no atlas
  embedded, inside a frame sandboxed to `allow-scripts allow-popups` (an opaque origin).
  The repository page sends it the atlas by `postMessage` once it reports ready; it
  accepts the message only from its parent. The repository page's content security
  policy has no inline script or style at all. (A first version embedded the viewer with
  `srcdoc` and allowed its inline code by hash; a cached page with old hashes next to a
  new wheel broke it, so the two now share only the atlas format.)

## Consequences

- No server, no account, no stored scans: files go from GitHub to the visitor's tab.
- Unauthenticated GitHub API use allows 60 file-list requests an hour per network; the
  page says when the limit is hit and when it resets.
- `/<owner>/<repo>` pages are served with HTTP status 404 by GitHub Pages, which search
  engines treat as missing. A custom domain behind a host with rewrite rules would fix
  that; the page itself would not change.
- Verified: on pallets/click and colinhacks/zod the browser scan finds the same
  scenario ids as `gitscenario scan` on a clone of the same commit.
