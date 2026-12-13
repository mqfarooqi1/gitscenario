from __future__ import annotations

import json
import re
import textwrap
from pathlib import Path

import pytest

from gitscenario.atlas import scan
from gitscenario.compare import compare
from gitscenario.export import atlas_html, atlas_markdown, comparison_json, comparison_markdown
from gitscenario.ingest import open_local
from gitscenario.store import build_index, fts_query, search

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


@pytest.fixture(scope="module")
def cart():
    return scan(open_local(EXAMPLES / "python-cart"))


# ---------------------------------------------------------------- search


@pytest.mark.parametrize(
    "text",
    ['"', "a OR", "NEAR(", "x AND NOT y", "col:val", "*", "^start", "'; DROP TABLE scenario; --"],
)
def test_fts_query_never_passes_raw_syntax(tmp_path, cart, text):
    db = tmp_path / "a.db"
    build_index(cart, db)
    search(db, text)  # must not raise
    q = fts_query(text)
    if q is not None:
        for part in q.split(" OR "):
            assert re.fullmatch(r'"\w+"\*', part)


def test_fts_query_empty_input():
    assert fts_query("   ") is None
    assert fts_query("!!!") is None


def test_search_ranks_relevant_scenarios(tmp_path, cart):
    db = tmp_path / "a.db"
    build_index(cart, db)
    hits = search(db, "discount code")
    assert hits
    assert "discount" in hits[0].title.lower() or "code" in hits[0].title.lower()
    assert search(db, "zzzznotthere") == []


# ---------------------------------------------------------------- compare


def _scan_src(tmp_path: Path, name: str, src: str):
    d = tmp_path / name
    d.mkdir()
    (d / "test_m.py").write_text(textwrap.dedent(src), encoding="utf-8")
    return scan(open_local(d))


def test_compare_identical_atlases(cart):
    c = compare(cart, cart)
    assert c.summary()["unchanged"] == len(cart.scenarios)
    assert not c.added and not c.removed and not c.changed


def test_compare_detects_assertion_exception_and_status_changes(tmp_path):
    before = _scan_src(
        tmp_path,
        "b",
        """
        import pytest
        def test_a():
            assert f(1) == 2
        def test_b():
            assert g()
        def test_gone():
            assert 1
    """,
    )
    after = _scan_src(
        tmp_path,
        "a",
        """
        import pytest
        def test_a():
            assert f(1) == 3
            with pytest.raises(ValueError):
                f(-1)
        @pytest.mark.skip
        def test_b():
            assert g()
        def test_new():
            assert 2
    """,
    )
    c = compare(before, after)
    s = c.summary()
    assert (s["added"], s["removed"], s["changed"]) == (1, 1, 2)
    assert s["error_handling_added"] == 1
    a = next(ch for ch in c.changed if ch.after.qualname == "test_a")
    assert a.added_assertions == ["f(1) == 3"] and a.removed_assertions == ["f(1) == 2"]
    b = next(ch for ch in c.changed if ch.after.qualname == "test_b")
    assert b.status_change == "active -> skipped"


def test_compare_flags_renames_as_uncertain(tmp_path):
    before = _scan_src(tmp_path, "b", "def test_applies_discount_code():\n    assert 1\n")
    after = _scan_src(tmp_path, "a", "def test_applies_discount_codes():\n    assert 1\n")
    c = compare(before, after)
    assert len(c.changed) == 1 and c.changed[0].uncertain
    assert "uncertain" in comparison_markdown(c).lower()


def test_comparison_json_is_valid(tmp_path, cart):
    data = json.loads(comparison_json(compare(cart, cart)))
    assert data["summary"]["unchanged"] == len(cart.scenarios)


# ---------------------------------------------------------------- export


def test_markdown_states_evidence_class(cart):
    md = atlas_markdown(cart)
    assert "test-specified" in md.lower() or "test_specified" in md
    assert "runtime" in md.lower()


def test_html_escapes_script_breakout(tmp_path):
    atlas = _scan_src(
        tmp_path,
        "x",
        '''
        def test_x():
            """</script><script>alert(1)</script> \\u2028 & <!--"""
            assert "</script>" != "<img src=x onerror=alert(1)>"
    ''',
    )
    html = atlas_html(atlas)
    body = html.split('id="atlas-data"', 1)[1]
    payload = body.split("</script>", 1)[0]
    assert "</script" not in payload.lower()
    assert "<!--" not in payload
    assert "\u2028" not in payload
    assert "Content-Security-Policy" in html
    # The embedded JSON must still round-trip.
    start = payload.index(">") + 1
    data = json.loads(payload[start:])
    assert "</script>" in data["scenarios"][0]["title"]
