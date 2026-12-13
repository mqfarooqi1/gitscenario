"""Behavioural pull-request review: what does this change do to test-specified behaviour?

``review`` compares the atlas at the merge-base of a pull request with the atlas at its
head, the same range GitHub shows as the PR diff, and turns the comparison into
findings with stable rule ids, so CI can gate on them and reviewers can read them.

Everything here is derived from test source and static call resolution:

* a finding says the *tests* specify less, more or something else; it never claims
  runtime behaviour changed;
* "impacted scenarios" are scenarios whose statically inferred subjects resolve to a
  changed source file. Resolution is heuristic, so an empty list is not proof that no
  test covers a file, and every such statement in a report says so.

No repository code is executed: both sides are read through ``git archive``.
"""

from __future__ import annotations

import posixpath
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from gitscenario.atlas import scan
from gitscenario.bir.models import Atlas, Scenario
from gitscenario.compare import Comparison, ScenarioChange, compare
from gitscenario.ingest import SAFE_REF, SOURCE_SUFFIXES, IngestError, export_ref, run_git

Severity = Literal["error", "warning", "notice"]
SEVERITY_ORDER: dict[str, int] = {"notice": 0, "warning": 1, "error": 2}


@dataclass(frozen=True)
class Rule:
    id: str
    name: str
    severity: Severity
    summary: str


RULES: dict[str, Rule] = {
    r.id: r
    for r in (
        Rule(
            "GS101",
            "scenario-removed",
            "warning",
            "A test-specified scenario no longer exists at the head of the change.",
        ),
        Rule(
            "GS102",
            "assertions-weakened",
            "warning",
            "A scenario lost more assertions than it gained.",
        ),
        Rule(
            "GS103",
            "error-case-removed",
            "warning",
            "A scenario no longer expects an error it used to expect.",
        ),
        Rule(
            "GS104",
            "scenario-disabled",
            "warning",
            "An active scenario became skipped, expected-to-fail or todo.",
        ),
        Rule(
            "GS105",
            "focused-scenario",
            "error",
            "A scenario is focused (.only / fit / fdescribe): the runner skips every other "
            "test in the file or suite.",
        ),
        Rule(
            "GS106",
            "untested-source-change",
            "notice",
            "A changed source file is not a resolved subject of any scenario.",
        ),
        Rule(
            "GS107",
            "uncertain-match",
            "notice",
            "A scenario was paired with its earlier version by title similarity only.",
        ),
        Rule(
            "GS108",
            "scenario-without-assertion",
            "notice",
            "A new scenario has no explicit assertion or expected error.",
        ),
    )
}


@dataclass(frozen=True)
class Finding:
    rule: str
    message: str
    file: str | None = None
    line: int | None = None
    scenario_id: str | None = None
    exists_at_head: bool = True

    @property
    def severity(self) -> Severity:
        return RULES[self.rule].severity

    @property
    def name(self) -> str:
        return RULES[self.rule].name


@dataclass(frozen=True)
class FileChange:
    status: str  # A, M, D, R, C, T as reported by git
    path: str
    old_path: str | None = None


@dataclass
class Review:
    base_ref: str
    head_ref: str
    base_commit: str
    head_commit: str
    merge_base: str
    comparison: Comparison
    files: list[FileChange]
    findings: list[Finding] = field(default_factory=list)
    impacted: dict[str, list[Scenario]] = field(default_factory=dict)
    untested: list[str] = field(default_factory=list)
    head_diagnostics: int = 0

    def counts(self) -> dict[str, int]:
        out = {"error": 0, "warning": 0, "notice": 0}
        for f in self.findings:
            out[f.severity] += 1
        return out

    def fails(self, threshold: str) -> bool:
        if threshold == "never":
            return False
        bar = SEVERITY_ORDER[threshold]
        return any(SEVERITY_ORDER[f.severity] >= bar for f in self.findings)

    @property
    def source_files_changed(self) -> list[str]:
        return [
            c.path for c in self.files if c.status != "D" and Path(c.path).suffix in SOURCE_SUFFIXES
        ]


# ----------------------------------------------------------------------- git helpers


def resolve_commit(repo: Path, ref: str) -> str:
    if not SAFE_REF.match(ref):
        raise IngestError(f"invalid git ref: {ref!r}")
    return run_git(
        ["rev-parse", "--verify", "--end-of-options", ref + "^{commit}"], cwd=repo
    ).strip()


def merge_base(repo: Path, base: str, head: str) -> str:
    """Merge-base of two commit ids; explains the usual CI cause when history is missing."""
    try:
        return run_git(["merge-base", base, head], cwd=repo).strip()
    except IngestError as exc:
        shallow = run_git(["rev-parse", "--is-shallow-repository"], cwd=repo).strip()
        hint = (
            " The clone is shallow: fetch full history (actions/checkout with `fetch-depth: 0`)."
            if shallow == "true"
            else ""
        )
        raise IngestError(f"no merge-base between the two refs.{hint}") from exc


def changed_files(repo: Path, base: str, head: str) -> list[FileChange]:
    """Files changed between two commit ids, with renames detected."""
    out = run_git(
        ["diff", "--name-status", "-z", "-M", "--no-ext-diff", "--no-textconv", base, head],
        cwd=repo,
        timeout=120,
    )
    tokens = out.split("\0")
    changes: list[FileChange] = []
    i = 0
    while i < len(tokens) and tokens[i]:
        status = tokens[i][0]
        if status in {"R", "C"}:
            changes.append(FileChange(status, tokens[i + 2], tokens[i + 1]))
            i += 3
        else:
            changes.append(FileChange(status, tokens[i + 1]))
            i += 2
    return changes


# ------------------------------------------------------------------ subject → file

_NON_PRODUCT_DIRS = frozenset(
    {"test", "tests", "__tests__", "testing", "docs", "doc", "examples", "example", "benchmarks"}
)
_NON_PRODUCT_NAMES = frozenset({"conftest.py", "setup.py", "noxfile.py", "tasks.py"})


def is_product_source(path: str) -> bool:
    """Whether a changed file is product code a scenario could specify.

    Test helpers, documentation, examples and build or tool configuration are not, so a
    change to them never raises an untested-source notice.
    """
    p = Path(path)
    if p.suffix not in SOURCE_SUFFIXES or p.name in _NON_PRODUCT_NAMES:
        return False
    if ".config." in p.name or p.name.startswith("."):
        return False
    return not any(part.lower() in _NON_PRODUCT_DIRS for part in p.parts[:-1])


def _python_module(path: str) -> str | None:
    p = Path(path)
    if p.suffix != ".py":
        return None
    parts = list(p.with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts.pop()
    if parts and parts[0] in {"src", "lib"}:
        parts.pop(0)
    return ".".join(parts) or None


def _js_candidates(test_file: str, spec: str) -> set[str]:
    """Repository paths a relative JS/TS import specifier could resolve to."""
    if not spec.startswith("."):
        return set()
    base = posixpath.normpath(posixpath.join(posixpath.dirname(test_file), spec))
    stem, ext = posixpath.splitext(base)
    exts = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts", ".cts")
    cands = {base}
    if ext in {".js", ".mjs", ".cjs", ".jsx"}:  # TS sources imported with a .js suffix
        cands |= {stem + e for e in exts}
    cands |= {base + e for e in exts}
    cands |= {f"{base}/index{e}" for e in exts}
    return cands


def subject_files(sc: Scenario, files: Iterable[str]) -> set[str]:
    """Which of ``files`` the scenario's statically inferred subjects point at."""
    hits: set[str] = set()
    files = list(files)
    py = {f: m for f in files if (m := _python_module(f))}
    for subj in sc.subjects:
        if "#" in subj:
            spec = subj.split("#", 1)[0]
            cands = _js_candidates(sc.file, spec)
            hits |= {f for f in files if f in cands}
        else:
            # Longest module prefix wins: 'pkg.mod.fn' matches pkg/mod.py, not pkg/__init__.py.
            best = max(
                (m for m in py.values() if subj == m or subj.startswith(m + ".")),
                key=len,
                default=None,
            )
            if best is not None:
                hits |= {f for f, m in py.items() if m == best}
    return hits


# -------------------------------------------------------------------------- findings


def _loc(sc: Scenario) -> tuple[str, int]:
    return sc.file, sc.evidence.span.start_line


def _who(sc: Scenario) -> str:
    return f"{sc.file}::{sc.qualname}" + (f"[{sc.param_id}]" if sc.param_id else "")


def _focused(sc: Scenario) -> bool:
    return sc.status.focused


def _inactive(sc: Scenario) -> bool:
    st = sc.status
    return st.skipped or st.expected_failure or st.todo


def findings_for(cmp: Comparison, deleted: set[str]) -> list[Finding]:
    out: list[Finding] = []

    def at(sc: Scenario, rule: str, msg: str) -> None:
        f, ln = _loc(sc)
        out.append(Finding(rule, msg, f, ln, sc.id, exists_at_head=f not in deleted))

    for sc in cmp.removed:
        f, ln = _loc(sc)
        out.append(
            Finding(
                "GS101",
                f"scenario removed: {sc.title} ({_who(sc)})",
                f,
                ln,
                sc.id,
                exists_at_head=False,
            )
        )
    for sc in cmp.added:
        if _focused(sc):
            at(sc, "GS105", f"new scenario is focused: {sc.title}")
        if not sc.assertions and not sc.exceptions and not _inactive(sc):
            at(sc, "GS108", f"new scenario has no explicit assertion: {sc.title}")
    for ch in cmp.changed:
        _changed_findings(ch, at)
    out.sort(key=lambda f: (-SEVERITY_ORDER[f.severity], f.rule, f.file or "", f.line or 0))
    return out


def _changed_findings(ch: ScenarioChange, at: Callable[[Scenario, str, str], None]) -> None:
    a, b = ch.after, ch.before
    if ch.uncertain:
        at(
            a,
            "GS107",
            f"matched by title similarity {ch.similarity}: {_who(b)} -> {_who(a)}",
        )
    if len(ch.removed_assertions) > len(ch.added_assertions):
        lost = len(ch.removed_assertions) - len(ch.added_assertions)
        at(a, "GS102", f"{lost} fewer assertion(s) in: {a.title}")
    for exc in ch.removed_exceptions:
        if exc not in ch.added_exceptions:
            at(a, "GS103", f"no longer expects {exc} in: {a.title}")
    if _inactive(a) and not _inactive(b):
        at(a, "GS104", f"scenario disabled ({ch.status_change}): {a.title}")
    if _focused(a) and not _focused(b):
        at(a, "GS105", f"scenario became focused: {a.title}")


# ---------------------------------------------------------------------------- driver


def review(
    repo: Path,
    base: str,
    head: str = "HEAD",
    *,
    progress: Callable[[str], None] | None = None,
    scan_fn: Callable[..., Atlas] = scan,
) -> Review:
    """Review the change ``merge-base(base, head)..head`` of a local repository."""
    say = progress or (lambda _m: None)
    root = repo.resolve()
    base_c = resolve_commit(root, base)
    head_c = resolve_commit(root, head)
    mb = merge_base(root, base_c, head_c)
    files = changed_files(root, mb, head_c)
    atlases: list[Atlas] = []
    for label, commit in (("merge-base", mb), ("head", head_c)):
        say(f"scanning {label} {commit[:10]} ...")
        checkout = export_ref(root, commit)
        try:
            atlases.append(scan_fn(checkout))
        finally:
            checkout.cleanup()
    before, after = atlases
    cmp = compare(before, after, f"{base} (merge-base {mb[:10]})", f"{head} ({head_c[:10]})")
    deleted = {c.path for c in files if c.status == "D"}
    rv = Review(
        base_ref=base,
        head_ref=head,
        base_commit=base_c,
        head_commit=head_c,
        merge_base=mb,
        comparison=cmp,
        files=files,
        findings=findings_for(cmp, deleted),
        head_diagnostics=sum(1 for d in after.diagnostics if d.severity != "info"),
    )
    tests_at_head = {s.file for s in after.scenarios}
    src = [f for f in rv.source_files_changed if f not in tests_at_head and is_product_source(f)]
    for sc in after.scenarios:
        for f in subject_files(sc, src):
            rv.impacted.setdefault(f, []).append(sc)
    for f in src:
        if f not in rv.impacted:
            rv.untested.append(f)
            rv.findings.append(
                Finding(
                    "GS106",
                    f"no scenario's resolved subjects point at {f} (static resolution; "
                    "a test may still exercise it indirectly)",
                    f,
                    1,
                )
            )
    return rv
