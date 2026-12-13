"""Repository ingestion: validated GitHub URLs, hardened shallow clones, bounded file walks.

Every repository is untrusted input. This module never executes repository code:
clones disable hooks, submodules, symlinks, credential helpers, user/system git
config (and therefore any configured filters), and every protocol except HTTPS.
File walks never follow symlinks and enforce file-count and byte budgets.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

GITHUB_URL = re.compile(
    r"^https://github\.com/"
    r"(?P<owner>[A-Za-z0-9](?:[A-Za-z0-9-]{0,38}))/"
    r"(?P<repo>[A-Za-z0-9._-]{1,100}?)"
    r"(?:\.git)?"
    r"(?:/tree/(?P<ref>[A-Za-z0-9._/-]{1,200}))?"
    r"/?$"
)
SAFE_REF = re.compile(r"^(?!-)(?!.*\.\.)[A-Za-z0-9._/-]{1,200}$")

SKIP_DIRS = frozenset(
    {
        ".git",
        "node_modules",
        ".venv",
        "venv",
        "env",
        "__pycache__",
        ".tox",
        ".nox",
        "dist",
        "build",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        "coverage",
        ".next",
        ".turbo",
        ".cache",
        "site-packages",
        ".gitscenario",
        "vendor",
    }
)
SOURCE_SUFFIXES = frozenset({".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".mts", ".cts"})
EXTRA_FILES = frozenset({"package.json", "pyproject.toml", "setup.cfg", "pytest.ini", "tox.ini"})


class IngestError(Exception):
    """Raised when a repository cannot be ingested safely. Message is user-facing."""


@dataclass(frozen=True)
class Limits:
    max_files: int = 20_000
    max_file_bytes: int = 1_000_000
    max_total_bytes: int = 200_000_000
    clone_timeout_s: int = 180


@dataclass(frozen=True)
class GitHubTarget:
    owner: str
    repo: str
    ref: str | None

    @property
    def url(self) -> str:
        return f"https://github.com/{self.owner}/{self.repo}"

    @property
    def slug(self) -> str:
        return f"{self.owner}__{self.repo}"


def parse_github_url(url: str) -> GitHubTarget:
    """Accept only https://github.com/<owner>/<repo>[.git][/tree/<ref>]."""
    m = GITHUB_URL.match(url.strip())
    if not m:
        raise IngestError(
            "only public GitHub repository URLs of the form "
            "https://github.com/<owner>/<repo> are accepted"
        )
    repo = m["repo"]
    if repo in {".", ".."} or repo.startswith("."):
        raise IngestError("invalid repository name")
    ref = m["ref"]
    if ref is not None and not SAFE_REF.match(ref):
        raise IngestError("invalid ref")
    return GitHubTarget(owner=m["owner"], repo=repo, ref=ref)


def safe_git_env(*, user_config: bool = False) -> dict[str, str]:
    """Environment for git subprocesses: no prompts, no askpass, no user/system config.

    ``user_config=True`` keeps the user's global and system config. Use it only for
    read-only queries on the user's own repository whose answer depends on that config
    (line-ending conversion decides whether ``git status`` reports a clean tree).
    The ``HARDENING`` overrides still apply on top.
    """
    keep = {"PATH", "SYSTEMROOT", "TEMP", "TMP", "HOME", "USERPROFILE", "LANG", "LC_ALL"}
    env = {k: v for k, v in os.environ.items() if k.upper() in keep}
    env.update(
        {
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_ASKPASS": "",
            "SSH_ASKPASS": "",
            "GIT_LFS_SKIP_SMUDGE": "1",
            "GIT_PROTOCOL_FROM_USER": "0",
        }
    )
    if not user_config:
        env["GIT_CONFIG_NOSYSTEM"] = "1"
        env["GIT_CONFIG_GLOBAL"] = os.devnull
    return env


HARDENING = [
    "-c",
    "core.hooksPath=" + os.devnull,
    "-c",
    "core.symlinks=false",
    "-c",
    "core.fsmonitor=false",
    "-c",
    "protocol.allow=never",
    "-c",
    "protocol.https.allow=always",
    "-c",
    "submodule.recurse=false",
    "-c",
    "credential.helper=",
    "-c",
    "http.followRedirects=false",
    "-c",
    "transfer.fsckObjects=true",
]


def run_git(
    args: list[str], cwd: Path | None = None, timeout: int = 60, *, user_config: bool = False
) -> str:
    """Run git with an argument array (never a shell) and the hardened environment."""
    try:
        proc = subprocess.run(
            ["git", *HARDENING, *args],
            cwd=cwd,
            env=safe_git_env(user_config=user_config),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            stdin=subprocess.DEVNULL,
        )
    except FileNotFoundError as exc:
        raise IngestError("git is not installed or not on PATH") from exc
    except subprocess.TimeoutExpired as exc:
        raise IngestError(f"git {args[0]} timed out after {timeout}s") from exc
    if proc.returncode != 0:
        msg = (proc.stderr or proc.stdout).strip().splitlines()
        raise IngestError(f"git {args[0]} failed: {msg[-1] if msg else 'unknown error'}")
    return proc.stdout


@dataclass
class Checkout:
    """A repository on disk ready for scanning. Call ``cleanup`` for temporary ones."""

    root: Path
    kind: Literal["local", "github", "git-ref"]
    location: str
    commit: str | None = None
    ref: str | None = None
    dirty: bool | None = None
    _tmp: Path | None = field(default=None, repr=False)

    def cleanup(self) -> None:
        if self._tmp is not None and self._tmp.exists():
            shutil.rmtree(self._tmp, ignore_errors=True, onexc=_chmod_retry)
            self._tmp = None


def _chmod_retry(func, path, _exc):  # type: ignore[no-untyped-def]
    # Git marks pack files read-only; Windows refuses to delete them otherwise.
    try:
        Path(path).chmod(0o700)
        func(path)
    except OSError:
        pass


def clone_github(target: GitHubTarget, limits: Limits | None = None) -> Checkout:
    limits = limits or Limits()
    tmp = Path(tempfile.mkdtemp(prefix="gitscenario-"))
    dest = tmp / "repo"
    args = [
        "clone",
        "--depth",
        "1",
        "--single-branch",
        "--no-recurse-submodules",
        "--no-tags",
        "--quiet",
    ]
    if target.ref:
        args += ["--branch", target.ref]
    args += ["--", target.url + ".git", str(dest)]
    try:
        run_git(args, timeout=limits.clone_timeout_s)
        commit = run_git(["rev-parse", "HEAD"], cwd=dest).strip()
    except IngestError:
        shutil.rmtree(tmp, ignore_errors=True, onexc=_chmod_retry)
        raise
    return Checkout(
        root=dest, kind="github", location=target.url, commit=commit, ref=target.ref, _tmp=tmp
    )


def open_local(path: Path) -> Checkout:
    root = path.resolve()
    if not root.is_dir():
        raise IngestError(f"not a directory: {path}")
    commit: str | None = None
    dirty: bool | None = None
    if (root / ".git").exists():
        try:
            commit = run_git(["rev-parse", "HEAD"], cwd=root).strip()
            dirty = bool(
                run_git(
                    ["status", "--porcelain", "--untracked-files=no"], cwd=root, user_config=True
                ).strip()
            )
        except IngestError:
            commit = None
    # Only the directory name is recorded: absolute local paths can leak usernames.
    return Checkout(root=root, kind="local", location=root.name, commit=commit, dirty=dirty)


def export_ref(repo: Path, ref: str) -> Checkout:
    """Materialise a git ref of a local repository into a temporary directory (git archive)."""
    if not SAFE_REF.match(ref):
        raise IngestError(f"invalid git ref: {ref!r}")
    root = repo.resolve()
    commit = run_git(
        ["rev-parse", "--verify", "--end-of-options", ref + "^{commit}"], cwd=root
    ).strip()
    tmp = Path(tempfile.mkdtemp(prefix="gitscenario-ref-"))
    archive = tmp / "src.tar"
    dest = tmp / "repo"
    dest.mkdir()
    try:
        run_git(["archive", "--format=tar", "-o", str(archive), commit], cwd=root, timeout=120)
        _safe_untar(archive, dest)
    except Exception:
        shutil.rmtree(tmp, ignore_errors=True, onexc=_chmod_retry)
        raise
    archive.unlink(missing_ok=True)
    return Checkout(root=dest, kind="git-ref", location=root.name, commit=commit, ref=ref, _tmp=tmp)


def _safe_untar(archive: Path, dest: Path) -> None:
    import tarfile

    with tarfile.open(archive) as tf:
        # The 'data' filter rejects absolute paths, '..', links outside dest and devices.
        tf.extractall(dest, filter="data")


@dataclass
class WalkReport:
    files: list[Path] = field(default_factory=list)
    skipped: list[tuple[str, str]] = field(default_factory=list)
    total_bytes: int = 0


def walk_sources(root: Path, limits: Limits | None = None) -> WalkReport:
    """Collect candidate source files without following symlinks, within budgets."""
    limits = limits or Limits()
    report = WalkReport()
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        here = Path(dirpath)
        dirnames[:] = sorted(
            d for d in dirnames if d not in SKIP_DIRS and not (here / d).is_symlink()
        )
        for name in sorted(filenames):
            p = here / name
            if p.suffix not in SOURCE_SUFFIXES and name not in EXTRA_FILES:
                continue
            rel = p.relative_to(root).as_posix()
            if p.is_symlink():
                report.skipped.append((rel, "symlink"))
                continue
            try:
                size = p.stat().st_size
            except OSError:
                report.skipped.append((rel, "unreadable"))
                continue
            if size > limits.max_file_bytes:
                report.skipped.append((rel, f"larger than {limits.max_file_bytes} bytes"))
                continue
            if len(report.files) >= limits.max_files:
                raise IngestError(f"repository exceeds the {limits.max_files}-file budget")
            report.total_bytes += size
            if report.total_bytes > limits.max_total_bytes:
                raise IngestError(f"repository exceeds the {limits.max_total_bytes}-byte budget")
            report.files.append(p)
    return report
