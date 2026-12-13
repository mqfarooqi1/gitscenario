"""Scan a public GitHub repository inside a web browser (Pyodide).

The browser page fetches the repository's file list and the files chosen here from
GitHub, then hands their text to ``scan_files``. Nothing in this module touches the
network: deciding which files to fetch and scanning them are pure functions, so the
same rules are tested natively and run unchanged in WebAssembly.

Repository text stays data. Files are written into a private temporary directory under
names that were checked first, scanned by the normal static extractors, and the
directory is removed afterwards. Nothing is imported, built or run.
"""

from __future__ import annotations

import re
import shutil
import tempfile
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from gitscenario.atlas import scan
from gitscenario.bir.canonical import dump_atlas, seal
from gitscenario.bir.models import Diagnostic
from gitscenario.export import atlas_html, atlas_markdown
from gitscenario.extractors.js_tests import is_test_path as is_js_test
from gitscenario.extractors.python_tests import is_test_path as is_py_test
from gitscenario.ingest import GITHUB_URL, SAFE_REF, SKIP_DIRS, Checkout, Limits

MAX_FILES = 800
MAX_FILE_BYTES = 1_000_000
MAX_TOTAL_BYTES = 40_000_000

_SEGMENT = re.compile(r"^[^\x00-\x1f\\:*?\"<>|]+$")
_PACKAGE_JSON = re.compile(r"^(?:packages/[^/]+/)?package\.json$")


class WebInputError(ValueError):
    """Input the page should show to the visitor as is."""


@dataclass(frozen=True)
class Target:
    owner: str
    repo: str
    ref: str | None

    @property
    def url(self) -> str:
        return f"https://github.com/{self.owner}/{self.repo}"


def parse_target(text: str) -> Target:
    """Accept ``owner/repo``, ``owner/repo/tree/<ref>`` or a full github.com URL."""
    t = text.strip()
    if not t.startswith("https://"):
        t = "https://github.com/" + t.removeprefix("github.com/").lstrip("/")
    m = GITHUB_URL.match(t)
    if not m or m["repo"].startswith("."):
        raise WebInputError("enter a public GitHub repository, such as pallets/click")
    ref = m["ref"]
    if ref is not None and not SAFE_REF.match(ref):
        raise WebInputError("that branch or tag name is not valid")
    return Target(owner=m["owner"], repo=m["repo"], ref=ref)


def safe_path(path: str) -> bool:
    if not path or len(path) > 400 or path.startswith("/"):
        return False
    parts = path.split("/")
    return all(p not in {"", ".", ".."} and _SEGMENT.match(p) for p in parts)


def wanted(path: str) -> bool:
    return bool(is_py_test(path) or is_js_test(path) or _PACKAGE_JSON.match(path))


@dataclass
class Selection:
    fetch: list[str] = field(default_factory=list)
    skipped: list[tuple[str, str]] = field(default_factory=list)
    not_fetched: int = 0
    total_bytes: int = 0


def select_paths(entries: Iterable[Mapping[str, Any]]) -> Selection:
    """Choose which files of a GitHub tree listing to fetch, within the browser budget.

    ``entries`` are the items of ``GET /repos/{owner}/{repo}/git/trees/{sha}?recursive=1``.
    """
    sel = Selection()
    rows = sorted(
        (e for e in entries if e.get("type") == "blob"), key=lambda e: str(e.get("path", ""))
    )
    for e in rows:
        path = str(e.get("path", ""))
        if not wanted(path):
            continue
        if any(part in SKIP_DIRS for part in PurePosixPath(path).parts[:-1]):
            continue
        if not safe_path(path):
            sel.skipped.append((path[:200], "unsafe file name"))
            continue
        if str(e.get("mode", "")) == "120000":
            sel.skipped.append((path, "symlink"))
            continue
        size = int(e.get("size") or 0)
        if size > MAX_FILE_BYTES:
            sel.skipped.append((path, f"larger than {MAX_FILE_BYTES} bytes"))
            continue
        if len(sel.fetch) >= MAX_FILES or sel.total_bytes + size > MAX_TOTAL_BYTES:
            sel.not_fetched += 1
            continue
        sel.fetch.append(path)
        sel.total_bytes += size
    return sel


def scan_files(
    target: Target,
    commit: str | None,
    files: Mapping[str, str],
    skipped: Iterable[tuple[str, str]] = (),
    not_fetched: int = 0,
    tree_truncated: bool = False,
) -> dict[str, Any]:
    """Scan fetched file texts as one repository revision; return the export formats."""
    root = Path(tempfile.mkdtemp(prefix="gitscenario-web-"))
    try:
        for path, text in files.items():
            if not safe_path(path) or not wanted(path):
                continue
            dest = root.joinpath(*path.split("/"))
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(text, encoding="utf-8")
        checkout = Checkout(
            root=root, kind="github", location=target.url, commit=commit, ref=target.ref
        )
        atlas = scan(checkout, Limits(max_files=MAX_FILES * 2))
    finally:
        shutil.rmtree(root, ignore_errors=True)

    extra = [
        Diagnostic(severity="info", code="file-skipped", path=p, message=f"skipped: {why}")
        for p, why in skipped
    ]
    if not_fetched:
        extra.append(
            Diagnostic(
                severity="warning",
                code="browser-budget",
                message=(
                    f"{not_fetched} more test files were not fetched (browser limit "
                    f"{MAX_FILES} files); run the CLI for the whole repository"
                ),
            )
        )
    if tree_truncated:
        extra.append(
            Diagnostic(
                severity="warning",
                code="tree-truncated",
                message="GitHub truncated the file list; some test files may be missing",
            )
        )
    if extra:
        atlas = seal(atlas.model_copy(update={"diagnostics": [*atlas.diagnostics, *extra]}))
    st = atlas.stats
    return {
        "atlas_json": dump_atlas(atlas),
        "html": atlas_html(atlas),
        "markdown": atlas_markdown(atlas),
        "summary": {
            "scenarios": st.scenarios,
            "assertions": st.assertions,
            "expected_errors": st.exception_expectations,
            "test_files": st.test_files,
            "by_framework": dict(st.by_framework),
            "warnings": sum(1 for d in atlas.diagnostics if d.severity != "info"),
        },
    }
