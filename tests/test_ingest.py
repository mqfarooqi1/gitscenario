from __future__ import annotations

import os
import tarfile
from pathlib import Path

import pytest

from gitscenario.ingest import (
    IngestError,
    Limits,
    _safe_untar,
    export_ref,
    open_local,
    parse_github_url,
    safe_git_env,
    walk_sources,
)

from .conftest import git


@pytest.mark.parametrize(
    ("url", "owner", "repo", "ref"),
    [
        ("https://github.com/pallets/itsdangerous", "pallets", "itsdangerous", None),
        ("https://github.com/unjs/ufo.git", "unjs", "ufo", None),
        ("https://github.com/a/b/", "a", "b", None),
        ("https://github.com/a/b/tree/release/1.x", "a", "b", "release/1.x"),
        ("  https://github.com/a-b/c.d_e  ", "a-b", "c.d_e", None),
    ],
)
def test_accepts_public_github_urls(url, owner, repo, ref):
    t = parse_github_url(url)
    assert (t.owner, t.repo, t.ref) == (owner, repo, ref)
    assert t.url == f"https://github.com/{owner}/{repo}"


@pytest.mark.parametrize(
    "url",
    [
        "http://github.com/a/b",  # not https
        "git@github.com:a/b.git",  # ssh
        "ssh://git@github.com/a/b",
        "file:///etc/passwd",
        "https://gitlab.com/a/b",
        "https://github.com.evil.example/a/b",
        "https://user:pw@github.com/a/b",
        "https://github.com/a",
        "https://github.com/a/b/c",
        "https://github.com/../b",
        "https://github.com/a/..",
        "https://github.com/a/.hidden",
        "https://github.com/a/b/tree/..",
        "https://github.com/a/b/tree/-oUpload",
        "https://github.com/a/b/tree/x..y",
        "https://github.com/a/b?x=1",
        "https://github.com/a/b#frag",
        "https://github.com/-a/b",
        "--upload-pack=touch /tmp/x",
    ],
)
def test_rejects_everything_else(url):
    with pytest.raises(IngestError):
        parse_github_url(url)


def test_git_env_disables_prompts_hooks_and_user_config():
    env = safe_git_env()
    assert env["GIT_TERMINAL_PROMPT"] == "0"
    assert env["GIT_CONFIG_NOSYSTEM"] == "1"
    assert env["GIT_LFS_SKIP_SMUDGE"] == "1"
    assert env["GIT_CONFIG_GLOBAL"] == os.devnull


def test_walk_skips_vendored_dirs_large_files_and_respects_budget(tmp_path):
    (tmp_path / "node_modules" / "x").mkdir(parents=True)
    (tmp_path / "node_modules" / "x" / "a.test.js").write_text("it('x', ()=>{})")
    (tmp_path / ".venv").mkdir()
    (tmp_path / ".venv" / "test_v.py").write_text("def test_x(): pass")
    (tmp_path / "test_ok.py").write_text("def test_x(): pass")
    (tmp_path / "test_big.py").write_text("#" * 200)
    (tmp_path / "README.md").write_text("ignored")
    rep = walk_sources(tmp_path, Limits(max_file_bytes=100))
    assert [p.name for p in rep.files] == ["test_ok.py"]
    assert rep.skipped == [("test_big.py", "larger than 100 bytes")]
    with pytest.raises(IngestError):
        walk_sources(tmp_path, Limits(max_files=0))


@pytest.mark.skipif(os.name == "nt", reason="symlinks need privileges on Windows")
def test_walk_never_follows_symlinks(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "test_secret.py").write_text("def test_x(): pass")
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "link").symlink_to(outside, target_is_directory=True)
    (repo / "test_link.py").symlink_to(outside / "test_secret.py")
    rep = walk_sources(repo)
    assert rep.files == []
    assert rep.skipped == [("test_link.py", "symlink")]


def test_open_local_records_only_the_directory_name(git_repo):
    (git_repo / "a.py").write_text("x = 1\n")
    git(git_repo, "add", "a.py")
    git(git_repo, "commit", "-qm", "init")
    co = open_local(git_repo)
    assert co.location == "repo"
    assert co.commit and len(co.commit) == 40
    assert co.dirty is False
    (git_repo / "a.py").write_text("x = 2\n")
    assert open_local(git_repo).dirty is True


def test_open_local_rejects_files(tmp_path):
    f = tmp_path / "f.txt"
    f.write_text("")
    with pytest.raises(IngestError):
        open_local(f)


def test_export_ref_materialises_a_commit_and_cleans_up(git_repo):
    (git_repo / "test_a.py").write_text("def test_one(): assert 1\n")
    git(git_repo, "add", ".")
    git(git_repo, "commit", "-qm", "one")
    git(git_repo, "tag", "v1")
    (git_repo / "test_a.py").write_text("def test_two(): assert 2\n")
    git(git_repo, "commit", "-qam", "two")
    co = export_ref(git_repo, "v1")
    try:
        assert "test_one" in (co.root / "test_a.py").read_text()
        assert co.kind == "git-ref" and co.ref == "v1"
    finally:
        tmp = co.root.parent
        co.cleanup()
    assert not tmp.exists()


@pytest.mark.parametrize("ref", ["--output=/tmp/x", "a..b", "x;rm -rf /", "$(id)"])
def test_export_ref_rejects_unsafe_refs(git_repo, ref):
    with pytest.raises(IngestError):
        export_ref(git_repo, ref)


def test_safe_untar_rejects_path_traversal(tmp_path):
    evil = tmp_path / "evil.tar"
    payload = tmp_path / "p.txt"
    payload.write_text("pwned")
    with tarfile.open(evil, "w") as tf:
        tf.add(payload, arcname="../escaped.txt")
    dest = tmp_path / "dest"
    dest.mkdir()
    with pytest.raises(tarfile.TarError):
        _safe_untar(evil, dest)
    assert not (tmp_path / "escaped.txt").exists()


def test_safe_untar_rejects_absolute_symlinks(tmp_path):
    evil = tmp_path / "evil.tar"
    with tarfile.open(evil, "w") as tf:
        info = tarfile.TarInfo("link")
        info.type = tarfile.SYMTYPE
        info.linkname = str(Path(tmp_path).anchor)
        tf.addfile(info)
    dest = tmp_path / "dest"
    dest.mkdir()
    with pytest.raises(tarfile.TarError):
        _safe_untar(evil, dest)
