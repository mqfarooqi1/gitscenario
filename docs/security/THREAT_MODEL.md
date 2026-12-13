# Threat model

Scope: GitScenario 0.1.0 as a CLI run by a developer on their own machine against a local
directory or a public GitHub repository, plus `gitscenario serve` on localhost. A hosted
multi-tenant service is out of scope for 0.1.0 and needs its own model (sandboxing,
quotas, isolation) before it exists.

## Assets

1. The user's machine and files.
2. The user's credentials (git credential helpers, tokens, SSH keys).
3. Private source code of local repositories the user scans.
4. Integrity of the atlas (a user may act on what it says).

## Trust boundaries

Everything inside a scanned repository is **untrusted data**: file contents, file names,
symlinks, git configuration, test names, docstrings, READMEs. The atlas built from it is
also untrusted when opened in a browser.

## Threats and mitigations

| # | Threat | Mitigation | Verified by |
|---|---|---|---|
| T1 | Code execution from the scanned repo (conftest, setup.py, package scripts, test code). | Nothing is imported, built, installed or run. Python via `ast.parse`; JS/TS via Tree-sitter. | Design; no `exec`/`import` of repo paths in `src/`. |
| T2 | Git hooks, filters, fsmonitor, submodules or LFS run code during clone. | `core.hooksPath=/dev/null`, `core.fsmonitor=false`, `--no-recurse-submodules`, `submodule.recurse=false`, `GIT_LFS_SKIP_SMUDGE=1`; global/system config ignored for remote clones. | `test_git_env_disables_prompts_hooks_and_user_config` |
| T3 | Argument or option injection into git via URL or ref. | Strict URL regex (https://github.com/owner/repo only); ref allow-list rejecting leading `-` and `..`; `--` separators; `--end-of-options`; argument arrays, never a shell. | `test_rejects_everything_else`, `test_export_ref_rejects_unsafe_refs` |
| T4 | Non-GitHub hosts, SSH, file://, redirects to other hosts. | URL regex; `protocol.allow=never` except https; `http.followRedirects=false`. | `test_rejects_everything_else` |
| T5 | Credential use or leakage. | `credential.helper=` empty, `GIT_TERMINAL_PROMPT=0`, empty askpass; public repos only; no token support in 0.1.0. | `test_git_env_disables_prompts_hooks_and_user_config` |
| T6 | Path traversal or symlink escape while reading files. | `os.walk(followlinks=False)`, symlinked files and dirs skipped; `core.symlinks=false` on clone; `tarfile` `filter="data"` for `git archive` output. | `test_walk_never_follows_symlinks` (POSIX), `test_safe_untar_rejects_path_traversal`, `test_safe_untar_rejects_absolute_symlinks` |
| T7 | Resource exhaustion (huge repos, huge files, parametrisation bombs, deep graphs). | File count, per-file and total size budgets; clone timeout; 256-row cap on parametrisation; bounded BFS. | `test_walk_skips_vendored_dirs_large_files_and_respects_budget`, `test_neighbourhood_is_bounded_and_cycle_safe` |
| T8 | XSS in the HTML viewer from test names or snippets. | JSON embedded with `<`, `>`, `&`, U+2028, U+2029 escaped; DOM built with `textContent` only (no `innerHTML`, `eval` or inline handlers in `viewer.html`). CSP `default-src 'none'` blocks every network load, forms and `<base>`; it must allow `'unsafe-inline'` script because the viewer is one file, so the escaping is the primary control. | `test_html_escapes_script_breakout` |
| T9 | SQL/FTS injection through search queries. | Every token quoted and prefix-matched; parameters bound; index opened read-only. | `test_fts_query_never_passes_raw_syntax` |
| T10 | Viewer exposed to the network. | Binds 127.0.0.1 by default; warns on any other host; serves exactly two paths; `nosniff`, `no-store`. | Manual. |
| T11 | Private code sent to third parties. | No network calls except the clone the user asked for; no telemetry; no LLM calls in 0.1.0. | Design; grep for HTTP clients in `src/`. |
| T12 | Local path leakage in shared atlases. | `source.location` is the directory name only for local scans. | `test_source_location_never_leaks_absolute_paths` |
| T13 | Misleading output: test-specified behaviour mistaken for runtime fact. | Evidence classes on every claim; reports state that nothing is a runtime observation; uncertainties recorded. | `test_markdown_states_evidence_class` |
| T14 | Prompt injection via repository text into downstream LLM agents. | 0.1.0 calls no LLM. Consumers should treat BIR strings as untrusted data. | Documented here. |
| T15 | Hostile repository content in the in-browser scan (`/<owner>/<repo>` pages). | Files are fetched as text only and scanned by the same static extractors in Pyodide; file names are checked before they reach the in-memory file system (no `..`, absolute paths, control or reserved characters); symlinks and oversize files are skipped; budgets of 800 files, 1 MB each, 40 MB total. The viewer runs in an iframe sandboxed to `allow-scripts allow-popups` (opaque origin) and takes the atlas only from its parent by `postMessage`; the repository page's CSP allows no inline script or style. | `test_select_paths_refuses_symlinks_oversize_and_unsafe_names`, `test_safe_path`, `test_scan_files_ignores_unwanted_and_unsafe_names` |
| T16 | Supply chain of the in-browser runtime. | Pyodide is loaded from a pinned version on jsDelivr; the grammar wheels are built in CI from pinned release tags; the scanner wheel is built from the deployed commit. | `web-wheels` workflow. |

## Residual risks

- Parser bugs in CPython `ast` or Tree-sitter grammars on hostile input (crash or slowness).
  Partial parses are recorded as diagnostics; there is no per-file parse timeout yet.
- The `git` binary itself. GitScenario relies on the installed git; keep it updated.
- `gitscenario scan` on a local directory reads the user's own git config for the dirty
  check only (line-ending settings decide whether `git status` is clean). The `-c` hardening
  overrides still apply. A hostile repository-local config could still influence that one
  read-only command; it cannot enable hooks or fsmonitor.
- Windows: the symlink test is skipped without symlink privileges; the walker logic is the
  same on all platforms.
