from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import pytest

from gitscenario.cli import main

from .conftest import git

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def test_scan_search_explain_export_end_to_end(tmp_path, capsys):
    out = tmp_path / "out"
    assert main(["scan", str(EXAMPLES / "ts-auth"), "--out", str(out), "-q", "--json"]) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["stats"]["scenarios"] == 9
    for name in ("atlas.json", "atlas.db", "atlas.html", "atlas.md", ".gitignore"):
        assert (out / name).exists()

    assert main(["search", "admin write", "--atlas", str(out), "--json"]) == 0
    hits = json.loads(capsys.readouterr().out)
    assert hits and hits[0]["id"].startswith("sc_")

    sid = hits[0]["id"]
    assert main(["explain", sid[:8], "--atlas", str(out)]) == 0
    text = capsys.readouterr().out
    assert "auth.test.ts" in text

    assert main(["export", "--format", "markdown", "--atlas", str(out)]) == 0
    assert "# " in capsys.readouterr().out
    target = tmp_path / "x.html"
    assert main(["export", "--format", "html", "--atlas", str(out), "-o", str(target)]) == 0
    assert target.read_text(encoding="utf-8").lower().startswith("<!doctype html>")


def test_errors_exit_one_with_message(tmp_path, capsys):
    assert main(["scan", "https://evil.example/a/b"]) == 1
    assert "github" in capsys.readouterr().err.lower()
    assert main(["explain", "sc_nope", "--atlas", str(tmp_path)]) == 1
    assert "no atlas" in capsys.readouterr().err


def test_explain_rejects_short_ambiguous_prefix(tmp_path, capsys):
    out = tmp_path / "out"
    main(["scan", str(EXAMPLES / "python-cart"), "--out", str(out), "-q"])
    capsys.readouterr()
    assert main(["explain", "sc_", "--atlas", str(out)]) == 1


def test_compare_two_git_refs(git_repo, capsys):
    shutil.copytree(EXAMPLES / "python-cart", git_repo, dirs_exist_ok=True)
    git(git_repo, "add", ".")
    git(git_repo, "commit", "-qm", "v1")
    git(git_repo, "tag", "v1")
    t = git_repo / "tests" / "test_pricing.py"
    t.write_text(
        t.read_text(encoding="utf-8")
        + "\n\ndef test_added_later():\n    with pytest.raises(KeyError):\n        {}['x']\n",
        encoding="utf-8",
    )
    git(git_repo, "commit", "-qam", "v2")
    rc = main(["compare", "v1", "HEAD", "--repo", str(git_repo), "--format", "json", "-q"])
    assert rc == 0
    data = json.loads(capsys.readouterr().out)
    assert data["summary"]["added"] == 1
    assert data["summary"]["error_handling_added"] == 1


def test_schema_command(capsys):
    assert main(["schema"]) == 0
    assert json.loads(capsys.readouterr().out)["title"].startswith("GitScenario")


@pytest.mark.network
@pytest.mark.skipif(
    os.environ.get("GITSCENARIO_NETWORK_TESTS") != "1",
    reason="set GITSCENARIO_NETWORK_TESTS=1 to clone from GitHub",
)
def test_scan_real_public_repo(tmp_path, capsys):
    out = tmp_path / "out"
    url = "https://github.com/pallets/itsdangerous"
    assert main(["scan", url, "--out", str(out), "-q", "--json"]) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["stats"]["scenarios"] > 20
    atlas = json.loads((out / "atlas.json").read_text(encoding="utf-8"))
    assert atlas["source"]["location"] == url
