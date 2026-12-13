from __future__ import annotations

import json
from pathlib import Path

import pytest

from gitscenario.atlas import scan
from gitscenario.ingest import open_local
from gitscenario.web import (
    MAX_FILE_BYTES,
    MAX_FILES,
    Target,
    WebInputError,
    parse_target,
    safe_path,
    scan_files,
    select_paths,
    wanted,
)

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


@pytest.mark.parametrize(
    ("text", "owner", "repo", "ref"),
    [
        ("pallets/click", "pallets", "click", None),
        (" https://github.com/pallets/click ", "pallets", "click", None),
        ("github.com/pallets/click.git", "pallets", "click", None),
        ("pallets/click/tree/8.1.x", "pallets", "click", "8.1.x"),
        ("/pallets/click/", "pallets", "click", None),
    ],
)
def test_parse_target_accepts_repo_forms(text: str, owner: str, repo: str, ref: str) -> None:
    t = parse_target(text)
    assert (t.owner, t.repo, t.ref) == (owner, repo, ref)
    assert t.url == f"https://github.com/{owner}/{repo}"


@pytest.mark.parametrize(
    "text",
    [
        "",
        "click",
        "https://gitlab.com/a/b",
        "http://github.com/a/b",
        "a/.hidden",
        "a/b/tree/..",
        "a/b/tree/x..y",
        "a/b?x=1",
        "javascript:alert(1)",
    ],
)
def test_parse_target_rejects_everything_else(text: str) -> None:
    with pytest.raises(WebInputError):
        parse_target(text)


def _blob(path: str, size: int = 10, mode: str = "100644") -> dict[str, object]:
    return {"path": path, "type": "blob", "size": size, "mode": mode}


def test_select_paths_takes_only_test_files_and_package_json() -> None:
    sel = select_paths(
        [
            _blob("src/app.py"),
            _blob("tests/test_app.py"),
            _blob("web/login.spec.ts"),
            _blob("package.json"),
            _blob("packages/ui/package.json"),
            _blob("deep/nested/package.json"),
            _blob("node_modules/x/x.test.js"),
            _blob("build/test_gen.py"),
            {"path": "tests", "type": "tree"},
        ]
    )
    assert sel.fetch == [
        "package.json",
        "packages/ui/package.json",
        "tests/test_app.py",
        "web/login.spec.ts",
    ]


def test_select_paths_refuses_symlinks_oversize_and_unsafe_names() -> None:
    sel = select_paths(
        [
            _blob("tests/test_link.py", mode="120000"),
            _blob("tests/test_big.py", size=MAX_FILE_BYTES + 1),
            _blob("tests/a:b/test_x.py"),
            _blob("tests/../test_up.py"),
        ]
    )
    assert sel.fetch == []
    reasons = dict(sel.skipped)
    assert reasons["tests/test_link.py"] == "symlink"
    assert "larger" in reasons["tests/test_big.py"]
    assert reasons["tests/a:b/test_x.py"] == "unsafe file name"
    assert reasons["tests/../test_up.py"] == "unsafe file name"


def test_select_paths_keeps_to_the_file_budget() -> None:
    sel = select_paths([_blob(f"tests/test_{i:04d}.py") for i in range(MAX_FILES + 7)])
    assert len(sel.fetch) == MAX_FILES
    assert sel.not_fetched == 7


@pytest.mark.parametrize(
    ("path", "ok"),
    [
        ("tests/test_a.py", True),
        ("", False),
        ("/etc/passwd", False),
        ("a//b.py", False),
        ("a/./b.py", False),
        ("a\\b.py", False),
        ("a/b\x00.py", False),
    ],
)
def test_safe_path(path: str, ok: bool) -> None:
    assert safe_path(path) is ok


def _files(root: Path) -> dict[str, str]:
    return {
        p.relative_to(root).as_posix(): p.read_text(encoding="utf-8")
        for p in sorted(root.rglob("*"))
        if p.is_file() and wanted(p.relative_to(root).as_posix())
    }


@pytest.mark.parametrize("example", ["python-cart", "ts-auth"])
def test_scan_files_matches_the_native_scan(example: str) -> None:
    root = EXAMPLES / example
    native = sorted(s.id for s in scan(open_local(root)).scenarios)
    out = scan_files(Target("o", "r", None), "a" * 40, _files(root))
    atlas = json.loads(out["atlas_json"])
    assert sorted(s["id"] for s in atlas["scenarios"]) == native
    assert atlas["source"] == {
        "kind": "github",
        "location": "https://github.com/o/r",
        "commit": "a" * 40,
        "ref": None,
        "dirty": None,
    }
    assert out["summary"]["scenarios"] == len(native) > 0
    assert "<!doctype html>" in out["html"].lower()


def test_scan_files_ignores_unwanted_and_unsafe_names() -> None:
    out = scan_files(
        Target("o", "r", None),
        None,
        {
            "../escape/test_x.py": "def test_x():\n    assert 1\n",
            "src/app.py": "def test_hidden():\n    assert 1\n",
            "tests/test_ok.py": "def test_ok():\n    assert 1 == 1\n",
        },
    )
    files = {s["file"] for s in json.loads(out["atlas_json"])["scenarios"]}
    assert files == {"tests/test_ok.py"}


def test_scan_files_reports_what_was_left_out() -> None:
    out = scan_files(
        Target("o", "r", None),
        None,
        {"tests/test_ok.py": "def test_ok():\n    assert 1 == 1\n"},
        skipped=[("tests/test_big.py", "larger than 1000000 bytes")],
        not_fetched=3,
        tree_truncated=True,
    )
    codes = {d["code"] for d in json.loads(out["atlas_json"])["diagnostics"]}
    assert {"file-skipped", "browser-budget", "tree-truncated"} <= codes
    assert out["summary"]["warnings"] == 2


def test_viewer_works_inside_the_sandboxed_frame() -> None:
    # The web page shows the viewer in a sandboxed frame with an opaque origin, where
    # history.replaceState can throw; inline style attributes would also need a CSP hole.
    viewer = (Path(__file__).resolve().parents[1] / "src/gitscenario/viewer.html").read_text(
        encoding="utf-8"
    )
    script = viewer.split("<script>", 1)[1]
    assert "style:" not in script and 'setAttribute("style"' not in script
    for line in script.splitlines():
        if "history.replaceState" in line:
            assert line.strip().startswith("try {"), line


def test_build_site_writes_the_repository_page_and_an_empty_viewer(tmp_path: Path) -> None:
    import importlib.util

    root = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location("build_site", root / "web/build_site.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    wheels = tmp_path / "wheels"
    wheels.mkdir()
    for name in (
        "gitscenario-0.1.0-py3-none-any.whl",
        "tree_sitter_javascript-0.23.1-cp39-abi3-pyemscripten_2026_0_wasm32.whl",
        "tree_sitter_typescript-0.23.2-cp39-abi3-pyemscripten_2026_0_wasm32.whl",
    ):
        (wheels / name).write_bytes(b"")
    out = tmp_path / "site"
    mod.build("/gitscenario/", wheels, out)

    page = (out / "404.html").read_text(encoding="utf-8")
    assert page == (out / "app.html").read_text(encoding="utf-8")
    assert '<base href="/gitscenario/">' in page
    assert "/gitscenario/wheels/gitscenario-0.1.0-py3-none-any.whl" in page
    assert "unsafe-inline" not in page and "unsafe-eval" not in page
    viewer = (out / "viewer.html").read_text(encoding="utf-8")
    assert '<script id="atlas-data" type="application/json">null</script>' in viewer
    assert "gitscenario-atlas" in viewer
