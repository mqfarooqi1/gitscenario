# Competitive analysis

Research date: 2026-12-13. Sources are listed per entry. Descriptions summarise what each
project says about itself in its public README or documentation on that date; they were not
independently benchmarked here. Where a claim could not be confirmed, this document says so.

## The question

Is there already an open-source tool that turns a repository's **tests** into a
**source-linked, evidence-classified behavioural model** that can be searched, explained,
exported and compared between versions, without executing the repository's code and without
an LLM?

Short answer from this research: several tools cover neighbouring ground (code knowledge
graphs, LLM-written repository docs, BDD living documentation, test-to-spec research), but
none found combines all of: static extraction from ordinary pytest/unittest/Jest/Vitest
tests, per-claim source evidence with an explicit evidence class, a versioned
intermediate representation, and version-to-version behavioural comparison. That is a
statement about what this search found, not a claim of being first.

## Neighbouring projects

| Project | What it does (per its own docs) | Overlap | Difference |
|---|---|---|---|
| GitNexus ([abhigyanpatwari/GitNexus](https://github.com/abhigyanpatwari/GitNexus)) | Builds a code knowledge graph with Tree-sitter, stores it in an embedded graph database, exposes it over MCP, offers impact detection. | Tree-sitter parsing, graph of code entities, agent-facing queries. | Models **code structure** (symbols, calls). GitScenario models **specified behaviour** (scenarios, inputs, expected outcomes, expected failures) taken from tests. |
| DeepWiki ([docs](https://docs.devin.ai/work-with-devin/deepwiki)) | LLM-generated wiki and Q&A for repositories; configurable via `.devin/wiki.json`; the docs note generated content can be inaccurate. | Explains a repository to newcomers. | GitScenario's MVP uses no LLM; every statement it shows is a span of the repository with an evidence class. Hypotheses are a separate, labelled class. |
| Executable Stories ([jagreehal/executable-stories](https://awesome.ecosyste.ms/projects/github.com%2Fjagreehal%2Fexecutable-stories)) | BDD-style stories written inside test frameworks that generate documentation. MIT. | Tests as documentation. | Requires authors to write stories in its DSL. GitScenario reads tests as they already are. |
| Serenity BDD living documentation ([docs](https://serenity-bdd.github.io/docs/reporting/living_documentation)) | Reports and living documentation from BDD test runs. | Behaviour documentation from tests. | Built from **executed** BDD runs. GitScenario is static and framework-agnostic within pytest/unittest/Jest/Vitest. |
| Storyteller, sphinx-testify | Documentation that embeds or links test results. | Same idea of tests as docs. | Documentation-first tooling; no behavioural model or comparison. |
| semctx ([hoklims/semctx](https://github.com/hoklims/semctx)) | Deterministic blast-radius analysis, contracts, a PR gate. | Determinism, change analysis. | Code-level impact; not a behaviour catalogue from tests. |
| semctx ([dwisiswant0/semctx](https://github.com/dwisiswant0/semctx)) | An MCP server for semantic code context. | Agent-facing context. | Code retrieval, not behaviour extraction. |
| ContextFlux ([divyanshu-iitian/ContextFlux](https://github.com/divyanshu-iitian/ContextFlux)) | Offline, cited code ranges served over MCP. | Citations to exact source ranges; offline. | Cites code for retrieval; does not model scenarios or expectations. |
| TestLens, Counterpatch | Named in the project brief. | — | **No public project matching these names and this domain was found** in this search. Not assessed. |

## Research

- *Can Formal Specifications Be Synthesized from Tests Alone?* —
  [arXiv:2608.13240](https://arxiv.org/pdf/2608.13240). Relevant to the premise that tests
  carry specification content; also a caution that tests under-specify.
- *Beyond Coverage and Kill Scores* — [arXiv:2606.10417](https://arxiv.org/html/2606.10417v1).
  Test-quality assessment beyond coverage; relevant to the "scenarios without assertions" and
  uncertainty signals GitScenario reports.
- [arXiv:2504.01294](https://arxiv.org/abs/2504.01294) — related work on deriving behavioural
  information from test suites.

## Positioning

GitScenario's defensible ground is **evidence discipline**, not breadth:

1. Every claim points at a file, line range and content hash at a commit.
2. Every claim carries an evidence class (`test_specified`, `statically_inferred`, ...),
   and nothing is ever shown as `observed` unless something was actually observed at run time
   (the MVP never runs code, so it never emits `observed`).
3. What could not be resolved statically is recorded as an uncertainty, not guessed.
4. The representation (BIR) is versioned and published as a JSON Schema so other tools can
   consume it.

## Risks

- Code-graph tools could add test-scenario extraction. Mitigation: keep BIR open and
  documented so GitScenario can be the interchange format rather than compete on graph size.
- LLM wiki tools are fast and broad. Mitigation: GitScenario's output is checkable; an
  optional, clearly labelled LLM layer can come later (see ROADMAP.md) without weakening that.
