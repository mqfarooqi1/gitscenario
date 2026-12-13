# ADR 0009 — Behavioural pull-request review

Status: accepted (2026-12-13)

## Context

`compare` answers "what changed between two revisions", but a pull request needs a
narrower question answered where reviewers already look: what does *this change* do to
the behaviour its tests specify, and which existing scenarios specify the code it touches?

## Decision

- `gitscenario review BASE [HEAD]` compares `merge-base(BASE, HEAD)` with `HEAD`, the
  range GitHub shows as the PR diff, so commits that landed on the base branch after the
  branch point are never reported as removals.
- Comparison results become findings with stable rule ids (GS101–GS108) and fixed
  severities. Only GS105 (a focused test, which silently disables the rest of a suite in
  CI) is an error by default; weakening is a warning; heuristics are notices.
- Exit status 3 means "a finding reached `--fail-on`", distinct from 1 (failure) and
  2 (usage).
- Outputs: PR-comment Markdown (one comment, found again by a hidden marker and updated
  in place), JSON, SARIF 2.1.0 and GitHub workflow annotations.
- Changed source files are mapped to scenarios through their statically inferred subjects.
  The mapping is heuristic; every report says so, and an unmapped file is a notice, never
  a warning.
- A composite action (`action.yml`) installs GitScenario from the action's own checkout,
  passes every input through environment variables, and comments only where the token
  allows it.

## Consequences

- Both revisions are read with `git archive`; no repository code runs, so the review is
  safe on `pull_request` events from forks. `pull_request_target` is not needed or advised.
- All repository text in Markdown and annotations is treated as hostile: mentions, HTML,
  links and table syntax are neutralised, and annotation data is escaped to one line.
- CI needs full history (`fetch-depth: 0`); a shallow clone gets an explicit error.
- Re-exported symbols (`pkg.Name` defined in `pkg/sub.py`) are attributed to the package
  `__init__`, so some changed modules show as unmapped. Recorded as a known limitation.
