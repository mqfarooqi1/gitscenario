from __future__ import annotations

import json
import re
import textwrap
from pathlib import Path

import pytest

from gitscenario.cli import EXIT_POLICY, main
from gitscenario.ingest import IngestError
from gitscenario.review import is_product_source, review, subject_files
from gitscenario.review_report import (
    COMMENT_MARKER,
    review_annotations,
    review_json,
    review_markdown,
    review_sarif,
    safe_text,
)
from tests.conftest import git

BASE_TESTS = """
import pytest
from shop.pricing import total, discount


def test_total_sums_lines():
    assert total([1, 2]) == 3
    assert total([]) == 0


def test_negative_rejected():
    with pytest.raises(ValueError):
        total([-1])


def test_discount_applies():
    assert discount(10, 0.5) == 5


def test_to_be_removed():
    assert total([5]) == 5
"""

HEAD_TESTS = """
import pytest
from shop.pricing import total, discount


def test_total_sums_lines():
    assert total([1, 2]) == 3


def test_negative_rejected():
    total([-1])


@pytest.mark.skip(reason="flaky")
def test_discount_applies():
    assert discount(10, 0.5) == 5


def test_new_without_assert():
    total([1])
"""

JS_BASE = """
import { add } from '../src/math.js';
describe('math', () => {
  it('adds', () => { expect(add(1, 2)).toBe(3); });
});
"""

JS_HEAD = """
import { add } from '../src/math.js';
describe('math', () => {
  it.only('adds', () => { expect(add(1, 2)).toBe(3); });
});
"""


def _write(root: Path, rel: str, text: str) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(textwrap.dedent(text), encoding="utf-8")


@pytest.fixture
def pr_repo(git_repo: Path) -> Path:
    r = git_repo
    _write(r, "src/shop/__init__.py", "")
    _write(r, "src/shop/pricing.py", "def total(xs):\n    return sum(xs)\n")
    _write(r, "src/shop/untested.py", "X = 1\n")
    _write(r, "tests/test_pricing.py", BASE_TESTS)
    _write(r, "src/math.ts", "export const add = (a: number, b: number) => a + b;\n")
    _write(r, "test/math.test.ts", JS_BASE)
    git(r, "add", "-A")
    git(r, "commit", "-q", "-m", "base")
    git(r, "checkout", "-q", "-b", "feature")
    _write(r, "src/shop/pricing.py", "def total(xs):\n    return sum(xs) + 0\n")
    _write(r, "src/shop/untested.py", "X = 2\n")
    _write(r, "src/math.ts", "export const add = (a: number, b: number) => b + a;\n")
    _write(r, "tests/test_pricing.py", HEAD_TESTS)
    _write(r, "test/math.test.ts", JS_HEAD)
    git(r, "add", "-A")
    git(r, "commit", "-q", "-m", "feature")
    # main moves on after the branch point: review must use the merge-base, so this
    # unrelated test must not show up as removed.
    git(r, "checkout", "-q", "main")
    _write(r, "tests/test_other.py", "def test_main_only():\n    assert 1 == 1\n")
    git(r, "add", "-A")
    git(r, "commit", "-q", "-m", "main moves")
    git(r, "checkout", "-q", "feature")
    return r


def _rules(rv) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for f in rv.findings:
        out.setdefault(f.rule, []).append(f.message)
    return out


def test_review_reports_each_regression_once(pr_repo: Path) -> None:
    rv = review(pr_repo, "main", "feature")
    rules = _rules(rv)
    assert len(rules["GS101"]) == 1 and "test_to_be_removed" in rules["GS101"][0]
    assert len(rules["GS102"]) == 1 and "sums lines" in rules["GS102"][0].lower()
    assert len(rules["GS103"]) == 1 and "ValueError" in rules["GS103"][0]
    assert len(rules["GS104"]) == 1 and "discount" in rules["GS104"][0].lower()
    assert len(rules["GS105"]) == 1 and "adds" in rules["GS105"][0]
    assert len(rules["GS108"]) == 1 and "without assert" in rules["GS108"][0].lower()
    # merge-base, not the moved tip of main
    assert all("main_only" not in m for ms in rules.values() for m in ms)
    assert rv.merge_base != rv.base_commit


def test_review_maps_changed_sources_to_scenarios(pr_repo: Path) -> None:
    rv = review(pr_repo, "main", "feature")
    assert set(rv.impacted) == {"src/shop/pricing.py", "src/math.ts"}
    assert rv.untested == ["src/shop/untested.py"]
    gs106 = [f for f in rv.findings if f.rule == "GS106"]
    assert [f.file for f in gs106] == ["src/shop/untested.py"]


def test_fail_on_thresholds(pr_repo: Path) -> None:
    rv = review(pr_repo, "main", "feature")
    assert rv.fails("error") and rv.fails("warning") and rv.fails("notice")
    assert not rv.fails("never")


def test_identical_refs_report_nothing(pr_repo: Path) -> None:
    rv = review(pr_repo, "feature", "feature")
    assert rv.findings == [] and rv.files == []
    assert "no behavioural regressions" in review_markdown(rv)


def test_cli_review_writes_outputs_and_exits_on_policy(pr_repo: Path, tmp_path: Path) -> None:
    md, js, sarif = tmp_path / "r.md", tmp_path / "r.json", tmp_path / "r.sarif"
    args = ["review", "main", "feature", "--repo", str(pr_repo), "-q"]
    out = ["--markdown", str(md), "--json", str(js), "--sarif", str(sarif)]
    assert main([*args, *out]) == EXIT_POLICY
    assert main([*args, "--fail-on", "never", *out]) == 0
    assert md.read_text(encoding="utf-8").startswith(COMMENT_MARKER)
    data = json.loads(js.read_text(encoding="utf-8"))
    assert data["counts"]["error"] == 1 and data["evidence_class"] == "test_specified"
    doc = json.loads(sarif.read_text(encoding="utf-8"))
    results = doc["runs"][0]["results"]
    # the removed scenario has no location at head and is left out of SARIF only
    assert {r["ruleId"] for r in results} == {"GS102", "GS103", "GS104", "GS105", "GS106", "GS108"}
    assert all(r["locations"][0]["physicalLocation"]["region"]["startLine"] >= 1 for r in results)


def test_shallow_or_unrelated_history_is_explained(git_repo: Path) -> None:
    _write(git_repo, "a.py", "x = 1\n")
    git(git_repo, "add", "-A")
    git(git_repo, "commit", "-q", "-m", "a")
    git(git_repo, "checkout", "-q", "--orphan", "other")
    git(git_repo, "commit", "-q", "-m", "b")
    with pytest.raises(IngestError, match="no merge-base"):
        review(git_repo, "main", "other")


def test_invalid_ref_rejected(git_repo: Path) -> None:
    with pytest.raises(IngestError, match="invalid git ref"):
        review(git_repo, "--output=/tmp/x")


# ------------------------------------------------------------ untrusted text


HOSTILE = "pwn @octocat <img src=x onerror=alert(1)> [x](http://evil) | ` #1\n::error::boom%"


def test_safe_text_neutralises_markdown_and_mentions() -> None:
    t = safe_text(HOSTILE)
    assert "@octocat" not in t and "<img" not in t and "\n" not in t
    assert "](" not in t and "http://" not in t
    assert re.search(r"(?<!\\)\|", t) is None


def test_annotations_cannot_inject_a_second_command(pr_repo: Path) -> None:
    rv = review(pr_repo, "main", "feature")
    rv.findings[0] = type(rv.findings[0])(
        rule="GS105", message=HOSTILE, file="a,b:c.py", line=3, scenario_id="sc_x"
    )
    text = review_annotations(rv)
    lines = text.splitlines()
    assert len(lines) == len(rv.findings)
    assert all(re.match(r"^::(error|warning|notice) ", ln) for ln in lines)
    assert "%0A::error::boom%25" in lines[0]
    assert "file=a%2Cb%3Ac.py,line=3," in lines[0]


def test_markdown_is_capped(pr_repo: Path) -> None:
    rv = review(pr_repo, "main", "feature")
    text = review_markdown(rv, max_chars=1500)
    assert len(text) <= 1500 + 400
    assert "truncated" in text
    assert text.count("<details>") == text.count("</details>")


def test_json_and_sarif_are_valid_json(pr_repo: Path) -> None:
    rv = review(pr_repo, "main", "feature")
    json.loads(review_json(rv))
    doc = json.loads(review_sarif(rv))
    assert doc["version"] == "2.1.0"
    ids = [r["id"] for r in doc["runs"][0]["tool"]["driver"]["rules"]]
    assert ids == sorted(ids)


# ------------------------------------------------------- subject resolution


def _sc(file: str, subjects: list[str]):
    from gitscenario.bir.models import EvidenceClass, EvidenceRef, Scenario, SourceSpan

    span = SourceSpan(path=file, start_line=1, end_line=1, sha256="0" * 64, snippet="")
    ev = EvidenceRef(id="ev_x", evidence_class=EvidenceClass.TEST_SPECIFIED, method="m", span=span)
    return Scenario(
        id="sc_x",
        title="t",
        language="python",
        framework="pytest",
        file=file,
        qualname="t",
        subjects=subjects,
        evidence=ev,
    )


@pytest.mark.parametrize(
    ("test_file", "subject", "files", "expected"),
    [
        ("tests/t.py", "pkg.mod.fn", ["src/pkg/mod.py", "src/pkg/__init__.py"], {"src/pkg/mod.py"}),
        (
            "tests/t.py",
            "pkg.fn",
            ["src/pkg/mod.py", "src/pkg/__init__.py"],
            {"src/pkg/__init__.py"},
        ),
        ("tests/t.py", "pkgx.fn", ["src/pkg/mod.py"], set()),
        ("test/a.test.ts", "../src/m.js#f", ["src/m.ts"], {"src/m.ts"}),
        ("test/a.test.ts", "../src/m#f", ["src/m/index.ts"], {"src/m/index.ts"}),
        ("test/a.test.ts", "lodash#f", ["lodash.ts"], set()),
    ],
)
def test_subject_files(test_file, subject, files, expected) -> None:
    assert subject_files(_sc(test_file, [subject]), files) == expected


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("src/click/core.py", True),
        ("lib/a.ts", True),
        ("docs/conf.py", False),
        ("tests/typing/typing_options.py", False),
        ("src/__tests__/x.ts", False),
        ("vite.config.ts", False),
        ("conftest.py", False),
        ("README.md", False),
    ],
)
def test_is_product_source(path, expected) -> None:
    assert is_product_source(path) is expected
