"""Scan orchestration: repository on disk -> sealed behavioural atlas (BIR document)."""

from __future__ import annotations

import json
from collections import defaultdict, deque
from collections.abc import Callable
from pathlib import Path

from gitscenario import __version__
from gitscenario.bir.canonical import seal, stable_id
from gitscenario.bir.models import (
    Atlas,
    AtlasStats,
    BehaviourGraph,
    Diagnostic,
    EdgeType,
    EvidenceClass,
    GraphEdge,
    GraphNode,
    NodeType,
    Precondition,
    Scenario,
    SourceInfo,
)
from gitscenario.extractors.base import RepoContext, registered
from gitscenario.ingest import Checkout, Limits, walk_sources

ProgressFn = Callable[[str], None]


def _package_deps(root: Path) -> frozenset[str]:
    deps: set[str] = set()
    for pj in [root / "package.json", *sorted(root.glob("packages/*/package.json"))][:50]:
        try:
            data = json.loads(pj.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        for key in ("dependencies", "devDependencies", "peerDependencies"):
            section = data.get(key)
            if isinstance(section, dict):
                deps.update(str(k) for k in section)
    return frozenset(deps)


def scan(
    checkout: Checkout, limits: Limits | None = None, progress: ProgressFn | None = None
) -> Atlas:
    """Extract every supported scenario from a checkout. Never executes repository code."""
    say = progress or (lambda _m: None)
    root = checkout.root
    walk = walk_sources(root, limits or Limits())
    say(f"found {len(walk.files)} candidate source files")
    ctx = RepoContext(commit=checkout.commit, package_json_deps=_package_deps(root))
    extractors = registered()
    scenarios: list[Scenario] = []
    diagnostics: list[Diagnostic] = [
        Diagnostic(severity="info", code="file-skipped", path=rel, message=f"skipped: {why}")
        for rel, why in walk.skipped
    ]
    fixtures: dict[str, list[Precondition]] = defaultdict(list)
    test_files = 0
    for path in walk.files:
        rel = path.relative_to(root).as_posix()
        handlers = [e for e in extractors if e.accepts(rel)]
        if not handlers:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            diagnostics.append(
                Diagnostic(
                    severity="info",
                    code="not-utf8",
                    path=rel,
                    message="file is not UTF-8 text; skipped",
                )
            )
            continue
        except OSError as exc:
            diagnostics.append(
                Diagnostic(severity="warning", code="unreadable", path=rel, message=str(exc))
            )
            continue
        for ex in handlers:
            res = ex.extract(rel, text, ctx)
            scenarios.extend(res.scenarios)
            diagnostics.extend(res.diagnostics)
            for f in res.fixtures:
                fixtures[f.name].append(f)
            if res.is_test_file:
                test_files += 1
    _attach_fixture_definitions(scenarios, fixtures)
    # Stable sort: parameter rows of one test keep their source order.
    scenarios.sort(key=lambda s: (s.file, s.evidence.span.start_line))
    _dedupe_ids(scenarios, diagnostics)
    say(f"extracted {len(scenarios)} scenarios from {test_files} test files")

    atlas = Atlas(
        generator=f"gitscenario/{__version__}",
        source=SourceInfo(
            kind=checkout.kind,
            location=checkout.location,
            commit=checkout.commit,
            ref=checkout.ref,
            dirty=checkout.dirty,
        ),
        scenarios=scenarios,
        graph=build_graph(scenarios),
        diagnostics=diagnostics,
        stats=_stats(scenarios, len(walk.files), test_files),
    )
    return seal(atlas)


def _attach_fixture_definitions(
    scenarios: list[Scenario], fixtures: dict[str, list[Precondition]]
) -> None:
    for sc in scenarios:
        for i, pre in enumerate(sc.preconditions):
            if pre.kind != "fixture" or pre.evidence is not None:
                continue
            defs = fixtures.get(pre.name)
            if not defs:
                continue
            # Prefer a definition in the same file, then the nearest conftest above it.
            same = [d for d in defs if d.evidence and d.evidence.span.path == sc.file]
            chosen = same[0] if same else _nearest_conftest(sc.file, defs)
            if chosen is not None:
                sc.preconditions[i] = chosen


def _nearest_conftest(test_file: str, defs: list[Precondition]) -> Precondition | None:
    parents = Path(test_file).parents
    best: tuple[int, Precondition] | None = None
    for d in defs:
        if d.evidence is None or not d.evidence.span.path.endswith("conftest.py"):
            continue
        conf_dir = Path(d.evidence.span.path).parent
        if conf_dir in parents:
            depth = len(conf_dir.parts)
            if best is None or depth > best[0]:
                best = (depth, d)
    return best[1] if best else None


def _dedupe_ids(scenarios: list[Scenario], diagnostics: list[Diagnostic]) -> None:
    seen: dict[str, int] = {}
    for sc in scenarios:
        if sc.id in seen:
            seen[sc.id] += 1
            original = sc.id
            sc.id = stable_id("sc", original, "dup", seen[original])
            diagnostics.append(
                Diagnostic(
                    severity="warning",
                    code="duplicate-test-identity",
                    path=sc.file,
                    message=f"two tests share the identity {sc.qualname!r}; "
                    "the later one received a derived id",
                )
            )
        else:
            seen[sc.id] = 0


def _stats(scenarios: list[Scenario], files: int, test_files: int) -> AtlasStats:
    by_fw: dict[str, int] = defaultdict(int)
    for s in scenarios:
        by_fw[s.framework] += 1
    return AtlasStats(
        files_scanned=files,
        test_files=test_files,
        scenarios=len(scenarios),
        assertions=sum(len(s.assertions) for s in scenarios),
        exception_expectations=sum(len(s.exceptions) for s in scenarios),
        scenarios_without_assertions=sum(
            1 for s in scenarios if not s.assertions and not s.exceptions
        ),
        uncertainties=sum(len(s.uncertainties) for s in scenarios),
        by_framework=dict(sorted(by_fw.items())),
    )


def build_graph(scenarios: list[Scenario]) -> BehaviourGraph:
    """Scenario-centred graph. Edges carry the method and evidence class that produced them."""
    nodes: dict[str, GraphNode] = {}
    edges: dict[tuple[str, str, str], GraphEdge] = {}

    def node(nid: str, ntype: NodeType, label: str) -> str:
        nodes.setdefault(nid, GraphNode(id=nid, type=ntype, label=label))
        return nid

    def edge(
        src: str, dst: str, etype: EdgeType, method: str, ec: EvidenceClass, evidence_id: str | None
    ) -> None:
        edges.setdefault(
            (src, dst, etype),
            GraphEdge(
                source=src,
                target=dst,
                type=etype,
                method=method,
                evidence_class=ec,
                evidence_id=evidence_id,
            ),
        )

    for sc in scenarios:
        sid = node(sc.id, "Scenario", sc.title)
        tid = node(stable_id("test", sc.file, sc.qualname), "Test", f"{sc.file}::{sc.qualname}")
        fid = node(stable_id("file", sc.file), "File", sc.file)
        edge(
            tid, sid, "VALIDATES", sc.evidence.method, EvidenceClass.TEST_SPECIFIED, sc.evidence.id
        )
        edge(
            tid, fid, "DEFINED_IN", sc.evidence.method, EvidenceClass.TEST_SPECIFIED, sc.evidence.id
        )
        for a in sc.assertions:
            aid = node(
                a.id,
                "Assertion",
                f"{'not ' if a.negated else ''}{a.actual} {a.operator} {a.expected or ''}",
            )
            edge(
                sid, aid, "ASSERTS", a.evidence.method, EvidenceClass.TEST_SPECIFIED, a.evidence.id
            )
        for x in sc.exceptions:
            xid = node(stable_id("exc", x.exception), "Exception", x.exception)
            edge(
                sid, xid, "EXPECTS", x.evidence.method, EvidenceClass.TEST_SPECIFIED, x.evidence.id
            )
        for subj in sc.subjects:
            fnid = node(stable_id("fn", subj), "Function", subj)
            edge(
                sid,
                fnid,
                "CALLS",
                f"{sc.evidence.method.split(':')[0]}:import-resolved-call",
                EvidenceClass.STATICALLY_INFERRED,
                sc.evidence.id,
            )
        for p in sc.preconditions:
            pid = node(
                stable_id("fixture", p.kind, p.name, p.evidence.span.path if p.evidence else ""),
                "Fixture",
                p.name,
            )
            edge(
                sid,
                pid,
                "DEPENDS_ON",
                p.evidence.method if p.evidence else "parameter-name",
                EvidenceClass.TEST_SPECIFIED if p.evidence else EvidenceClass.STATICALLY_INFERRED,
                p.evidence.id if p.evidence else None,
            )
    return BehaviourGraph(
        nodes=sorted(nodes.values(), key=lambda n: n.id),
        edges=sorted(edges.values(), key=lambda e: (e.source, e.target, e.type)),
    )


def neighbourhood(
    graph: BehaviourGraph, start: str, depth: int = 2, max_nodes: int = 200
) -> BehaviourGraph:
    """Bounded, cycle-safe breadth-first traversal (both edge directions)."""
    adj: dict[str, list[GraphEdge]] = defaultdict(list)
    for e in graph.edges:
        adj[e.source].append(e)
        adj[e.target].append(e)
    by_id = {n.id: n for n in graph.nodes}
    if start not in by_id:
        return BehaviourGraph()
    seen = {start}
    kept: dict[tuple[str, str, str], GraphEdge] = {}
    queue: deque[tuple[str, int]] = deque([(start, 0)])
    while queue:
        nid, d = queue.popleft()
        if d >= depth:
            continue
        for e in adj[nid]:
            other = e.target if e.source == nid else e.source
            if other not in seen and len(seen) >= max_nodes:
                continue
            kept[(e.source, e.target, e.type)] = e
            if other not in seen:
                seen.add(other)
                queue.append((other, d + 1))
    return BehaviourGraph(
        nodes=sorted((by_id[i] for i in seen if i in by_id), key=lambda n: n.id),
        edges=sorted(kept.values(), key=lambda e: (e.source, e.target, e.type)),
    )
