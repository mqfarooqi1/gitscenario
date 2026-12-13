"""Behavioural Time Machine (Phase 2 foundation): compare two atlases.

What this compares is *test-specified* behaviour. A change here means the tests now
specify something different; it is not proof that runtime behaviour changed.
Matching is explicit about confidence: exact identity, same test identity with a
different parameter id, or a title-similarity match that is flagged as uncertain.
"""

from __future__ import annotations

import difflib
from dataclasses import dataclass, field
from typing import Literal

from gitscenario.bir.models import Atlas, Scenario

MatchKind = Literal["exact", "same-test", "similar-title"]
SIMILARITY_THRESHOLD = 0.85


@dataclass
class ScenarioChange:
    match: MatchKind
    before: Scenario
    after: Scenario
    similarity: float
    added_assertions: list[str] = field(default_factory=list)
    removed_assertions: list[str] = field(default_factory=list)
    added_exceptions: list[str] = field(default_factory=list)
    removed_exceptions: list[str] = field(default_factory=list)
    status_change: str | None = None
    title_change: str | None = None

    @property
    def changed(self) -> bool:
        return bool(
            self.added_assertions
            or self.removed_assertions
            or self.added_exceptions
            or self.removed_exceptions
            or self.status_change
            or self.title_change
        )

    @property
    def uncertain(self) -> bool:
        return self.match == "similar-title"


@dataclass
class Comparison:
    before_label: str
    after_label: str
    added: list[Scenario] = field(default_factory=list)
    removed: list[Scenario] = field(default_factory=list)
    changed: list[ScenarioChange] = field(default_factory=list)
    unchanged: int = 0

    def summary(self) -> dict[str, int]:
        return {
            "added": len(self.added),
            "removed": len(self.removed),
            "changed": len(self.changed),
            "uncertain_matches": sum(1 for c in self.changed if c.uncertain),
            "unchanged": self.unchanged,
            "error_handling_added": sum(len(c.added_exceptions) for c in self.changed)
            + sum(len(s.exceptions) for s in self.added),
            "error_handling_removed": sum(len(c.removed_exceptions) for c in self.changed)
            + sum(len(s.exceptions) for s in self.removed),
        }


def _norm(text: str | None) -> str:
    return " ".join((text or "").split())


def _assertion_keys(s: Scenario) -> list[str]:
    return [
        _norm(f"{'not ' if a.negated else ''}{a.actual} {a.operator} {a.expected or ''}")
        for a in s.assertions
    ]


def _exception_keys(s: Scenario) -> list[str]:
    return [_norm(f"{x.exception} ({x.mechanism}) {x.match or ''}") for x in s.exceptions]


def _status(s: Scenario) -> str:
    st = s.status
    flags = [
        n
        for n, v in (
            ("skipped", st.skipped),
            ("xfail", st.expected_failure),
            ("todo", st.todo),
            ("only", st.focused),
        )
        if v
    ]
    if st.conditional:
        flags.append(f"if {st.conditional}")
    return ", ".join(flags) or "active"


def _multiset_diff(a: list[str], b: list[str]) -> tuple[list[str], list[str]]:
    rest = list(b)
    removed = []
    for x in a:
        if x in rest:
            rest.remove(x)
        else:
            removed.append(x)
    return rest, removed  # (added, removed)


def _diff(before: Scenario, after: Scenario, match: MatchKind, sim: float) -> ScenarioChange:
    ch = ScenarioChange(match=match, before=before, after=after, similarity=sim)
    ch.added_assertions, ch.removed_assertions = _multiset_diff(
        _assertion_keys(before), _assertion_keys(after)
    )
    ch.added_exceptions, ch.removed_exceptions = _multiset_diff(
        _exception_keys(before), _exception_keys(after)
    )
    sb, sa = _status(before), _status(after)
    if sb != sa:
        ch.status_change = f"{sb} -> {sa}"
    if _norm(before.title) != _norm(after.title):
        ch.title_change = f"{before.title!r} -> {after.title!r}"
    return ch


def compare(
    before: Atlas, after: Atlas, before_label: str = "before", after_label: str = "after"
) -> Comparison:
    result = Comparison(before_label=before_label, after_label=after_label)
    b_by_id = {s.id: s for s in before.scenarios}
    a_by_id = {s.id: s for s in after.scenarios}
    pairs: list[tuple[Scenario, Scenario, MatchKind, float]] = []
    for sid in sorted(b_by_id.keys() & a_by_id.keys()):
        pairs.append((b_by_id[sid], a_by_id[sid], "exact", 1.0))
    left_b = [s for s in before.scenarios if s.id not in a_by_id]
    left_a = [s for s in after.scenarios if s.id not in b_by_id]

    # Same test identity (file + qualname), different parameterisation id.
    by_test: dict[tuple[str, str], list[Scenario]] = {}
    for s in left_a:
        by_test.setdefault((s.file, s.qualname), []).append(s)
    still_b: list[Scenario] = []
    for s in left_b:
        cands = by_test.get((s.file, s.qualname))
        if cands and len(cands) == 1 and s.param_id is None and cands[0].param_id is None:
            pairs.append((s, cands.pop(), "same-test", 1.0))
        else:
            still_b.append(s)
    left_a = [s for v in by_test.values() for s in v]

    # Renames/moves: best title+qualname similarity, flagged as uncertain.
    remaining_a = list(left_a)
    for s in still_b:
        best: tuple[float, Scenario] | None = None
        key = f"{s.title} {s.qualname}"
        for t in remaining_a:
            if t.language != s.language:
                continue
            sim = difflib.SequenceMatcher(None, key, f"{t.title} {t.qualname}").ratio()
            if sim >= SIMILARITY_THRESHOLD and (best is None or sim > best[0]):
                best = (sim, t)
        if best is not None:
            remaining_a.remove(best[1])
            pairs.append((s, best[1], "similar-title", round(best[0], 3)))
        else:
            result.removed.append(s)
    result.added = remaining_a

    for b, a, kind, sim in pairs:
        ch = _diff(b, a, kind, sim)
        if ch.changed or kind != "exact":
            result.changed.append(ch)
        else:
            result.unchanged += 1
    result.changed.sort(key=lambda c: (c.after.file, c.after.qualname, c.after.param_id or ""))
    return result
