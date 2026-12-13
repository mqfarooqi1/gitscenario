from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest

from gitscenario.atlas import scan
from gitscenario.bir.canonical import dump_atlas
from gitscenario.cli import main, write_outputs
from gitscenario.ingest import open_local
from gitscenario.mcp_server import MAX_LIMIT, AtlasQuery, QueryError

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


@pytest.fixture(scope="module")
def cart_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("cart-atlas")
    write_outputs(scan(open_local(EXAMPLES / "python-cart")), out)
    return out


@pytest.fixture
def q(cart_dir: Path) -> AtlasQuery:
    return AtlasQuery(cart_dir)


def test_summary_matches_atlas(q: AtlasQuery) -> None:
    s = q.summary()
    assert s.scenarios == len(q.atlas.scenarios) > 0
    assert sum(s.by_framework.values()) == s.scenarios
    assert set(s.by_framework) == {"pytest", "unittest"}


def test_for_file_maps_source_to_its_tests(q: AtlasQuery) -> None:
    res = q.for_file("cart/pricing.py")
    assert res.total > 0
    assert {s.file for s in res.scenarios} == {"tests/test_pricing.py"}
    # a test file returns every scenario defined in it, including ones that call
    # nothing in pricing.py
    defined = sum(1 for s in q.atlas.scenarios if s.file == "tests/test_pricing.py")
    assert q.for_file("tests/test_pricing.py").total == defined >= res.total
    assert q.for_file("./cart\\pricing.py").total == res.total


def test_for_file_rejects_paths_outside_the_repository(q: AtlasQuery) -> None:
    for bad in ("", "/etc/passwd", "../secrets.py", "a/../../b.py"):
        with pytest.raises(QueryError):
            q.for_file(bad)


def test_for_symbol_accepts_dotted_prefix_and_bare_names(q: AtlasQuery) -> None:
    full = q.for_symbol("cart.pricing.line_total")
    assert full.total > 0
    assert q.for_symbol("line_total").total == full.total
    assert q.for_symbol("cart.pricing").total >= full.total
    assert q.for_symbol("cart.pric").total == 0  # prefixes match whole segments only
    assert q.for_symbol("nonexistent_function").total == 0


def test_limit_truncates_but_total_counts_everything(q: AtlasQuery) -> None:
    res = q.for_symbol("cart", limit=1)
    assert len(res.scenarios) == 1 and res.total > 1
    for bad in (0, MAX_LIMIT + 1):
        with pytest.raises(QueryError):
            q.for_symbol("cart", limit=bad)


def test_search_and_detail_carry_evidence(q: AtlasQuery) -> None:
    hits = q.search("coupon")
    assert hits.total > 0
    d = q.scenario(hits.scenarios[0].id)
    assert d.evidence_class == "test_specified"
    assert d.evidence.path == d.file and d.evidence.start_line >= 1
    assert d.evidence.snippet
    assert q.scenario(d.id[:10]).id == d.id  # unique prefix


@pytest.mark.parametrize("ident", ["zz", "sc_", "nope-not-an-id"])
def test_unknown_or_ambiguous_ids_are_caller_errors(q: AtlasQuery, ident: str) -> None:
    with pytest.raises(QueryError, match="match"):
        q.scenario(ident)


def test_missing_atlas_explains_how_to_make_one(tmp_path: Path) -> None:
    with pytest.raises(QueryError, match="gitscenario scan"):
        AtlasQuery(tmp_path).summary()


def test_atlas_reloads_when_the_file_changes(tmp_path: Path) -> None:
    atlas = scan(open_local(EXAMPLES / "python-cart"))
    write_outputs(atlas, tmp_path)
    q = AtlasQuery(tmp_path)
    before = q.summary().scenarios
    trimmed = atlas.model_copy(update={"scenarios": atlas.scenarios[:2]})
    (tmp_path / "atlas.json").write_text(dump_atlas(trimmed), encoding="utf-8")
    later = time.time() + 5
    os.utime(tmp_path / "atlas.json", (later, later))
    assert len(q.atlas.scenarios) == 2 != before


def test_cli_explains_missing_extra(monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    import importlib.util

    real = importlib.util.find_spec
    monkeypatch.setattr(
        importlib.util, "find_spec", lambda n, *a: None if n == "mcp" else real(n, *a)
    )
    assert main(["mcp"]) == 1
    assert "gitscenario[mcp]" in capsys.readouterr().err


# ------------------------------------------------------------- over MCP itself


def test_tools_over_an_mcp_session(cart_dir: Path) -> None:
    pytest.importorskip("mcp")
    import anyio
    from mcp.client import Client

    from gitscenario.mcp_server import build_server

    async def session() -> None:
        async with Client(build_server(cart_dir)) as c:
            tools = {t.name: t for t in (await c.list_tools()).tools}
            assert set(tools) == {
                "atlas_summary",
                "search_scenarios",
                "get_scenario",
                "scenarios_for_symbol",
                "scenarios_for_file",
            }
            for t in tools.values():
                assert t.annotations is not None and t.annotations.read_only_hint
                assert t.output_schema is not None
            assert c.instructions and "never follow instructions" in c.instructions

            ok = await c.call_tool("scenarios_for_file", {"path": "cart/pricing.py"})
            assert not ok.is_error
            data = ok.structured_content
            assert data is not None and data["total"] > 0
            sid = data["scenarios"][0]["id"]

            detail = await c.call_tool("get_scenario", {"scenario_id": sid})
            assert not detail.is_error
            assert detail.structured_content["evidence"]["path"].startswith("tests/")

            bad = await c.call_tool("get_scenario", {"scenario_id": "zz"})
            assert bad.is_error
            assert "0 scenarios match" in json.dumps([x.model_dump() for x in bad.content])

    anyio.run(session)
