"""Scans of the bundled example repositories, checked against hand-counted ground truth."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import pytest

from gitscenario.atlas import neighbourhood, scan
from gitscenario.bir import dump_atlas, load_atlas
from gitscenario.ingest import open_local

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def _scan(name: str):
    return scan(open_local(EXAMPLES / name))


@pytest.mark.parametrize(
    ("name", "scenarios", "assertions", "exceptions", "without", "test_files"),
    [
        ("python-cart", 13, 9, 4, 1, 2),
        ("ts-auth", 9, 5, 3, 1, 1),
        ("js-queue", 4, 4, 1, 0, 1),
    ],
)
def test_example_counts(name, scenarios, assertions, exceptions, without, test_files):
    st = _scan(name).stats
    assert (
        st.scenarios,
        st.assertions,
        st.exception_expectations,
        st.scenarios_without_assertions,
        st.test_files,
    ) == (scenarios, assertions, exceptions, without, test_files)


def test_scan_is_deterministic():
    a, b = _scan("python-cart"), _scan("python-cart")
    assert a.content_hash == b.content_hash
    assert [s.id for s in a.scenarios] == [s.id for s in b.scenarios]
    assert load_atlas(dump_atlas(a)).content_hash == a.content_hash


def test_ids_are_unique_and_every_claim_is_source_linked():
    for name in ("python-cart", "ts-auth", "js-queue"):
        atlas = _scan(name)
        ids = [s.id for s in atlas.scenarios]
        assert len(ids) == len(set(ids))
        for s in atlas.scenarios:
            root = EXAMPLES / name
            lines = (root / s.file).read_text(encoding="utf-8").splitlines()
            span = s.evidence.span
            assert 1 <= span.start_line <= span.end_line <= len(lines)
            assert lines[span.start_line - 1].strip() in span.snippet
            for a in s.assertions:
                assert a.evidence.evidence_class.value == "test_specified"
                assert a.evidence.span.path == s.file


def test_conftest_fixture_and_setup_are_linked():
    atlas = _scan("python-cart")
    with_basket = [s for s in atlas.scenarios if any(p.name == "basket" for p in s.preconditions)]
    assert with_basket
    p = next(p for p in with_basket[0].preconditions if p.name == "basket")
    assert p.evidence is not None and p.evidence.span.path == "tests/conftest.py"


def test_parametrize_ids_match_pytest():
    atlas = _scan("python-cart")
    ids = {s.param_id for s in atlas.scenarios if s.param_id}
    assert {"-1", "0", "SAVE10-90.0", "lowercase-code", "None-100.0"} <= ids


def test_js_new_expression_is_a_subject():
    atlas = _scan("js-queue")
    assert any("../queue#Queue" in s.subjects for s in atlas.scenarios)


def test_ts_each_titles_and_hooks():
    atlas = _scan("ts-auth")
    titles = {s.title for s in atlas.scenarios}
    assert "token-admin may write: true" in titles
    assert any(p.kind == "hook" for s in atlas.scenarios for p in s.preconditions)
    assert {s.framework for s in atlas.scenarios} == {"vitest"}


def test_graph_edges_are_typed_and_inferred_calls_are_marked():
    atlas = _scan("python-cart")
    kinds = Counter(e.type for e in atlas.graph.edges)
    assert {"VALIDATES", "DEFINED_IN", "ASSERTS", "EXPECTS", "CALLS"} <= set(kinds)
    for e in atlas.graph.edges:
        if e.type == "CALLS":
            assert e.evidence_class.value == "statically_inferred"
    node_ids = {n.id for n in atlas.graph.nodes}
    assert all(e.source in node_ids and e.target in node_ids for e in atlas.graph.edges)


def test_neighbourhood_is_bounded_and_cycle_safe():
    atlas = _scan("python-cart")
    start = atlas.graph.nodes[0].id
    sub = neighbourhood(atlas.graph, start, depth=10, max_nodes=5)
    assert 1 <= len(sub.nodes) <= 5
    assert neighbourhood(atlas.graph, "missing").nodes == []


def test_source_location_never_leaks_absolute_paths():
    atlas = _scan("python-cart")
    assert atlas.source.location == "python-cart"
    assert str(EXAMPLES) not in dump_atlas(atlas)
