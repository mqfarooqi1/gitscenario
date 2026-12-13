"""The extractor adapter interface.

An adapter turns one source file into BIR scenarios. Adapters are pure functions of
file text plus repository context: they never import, execute or install the code
they analyse. To add an ecosystem (Go, Rust, Java, ...), implement ``Extractor`` and
register it with ``register`` (or the ``gitscenario.extractors`` entry-point group);
the engine needs no changes. See docs/architecture/ADAPTERS.md.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from importlib.metadata import entry_points
from typing import Protocol, runtime_checkable

from gitscenario.bir.models import Diagnostic, Precondition, Scenario


@dataclass(frozen=True)
class RepoContext:
    """Facts about the repository that adapters may need (read-only)."""

    commit: str | None
    package_json_deps: frozenset[str] = frozenset()


@dataclass
class FileResult:
    scenarios: list[Scenario] = field(default_factory=list)
    diagnostics: list[Diagnostic] = field(default_factory=list)
    fixtures: list[Precondition] = field(default_factory=list)
    """Shared setup definitions found in the file (e.g. pytest fixtures), by name."""
    is_test_file: bool = False


@runtime_checkable
class Extractor(Protocol):
    name: str
    """Stable adapter name, e.g. 'python-ast'."""

    def accepts(self, rel_path: str) -> bool:
        """Cheap filename test: should this file be read and offered to ``extract``?"""
        ...

    def extract(self, rel_path: str, text: str, ctx: RepoContext) -> FileResult:
        """Extract scenarios from one file. Must not raise on malformed input."""
        ...


_REGISTRY: list[Extractor] = []


def register(extractor: Extractor) -> None:
    if any(e.name == extractor.name for e in _REGISTRY):
        return
    _REGISTRY.append(extractor)


def registered() -> list[Extractor]:
    if not _REGISTRY:
        _load_builtin()
        _load_plugins()
    return list(_REGISTRY)


def _load_builtin() -> None:
    from gitscenario.extractors.js_tests import JsTestExtractor
    from gitscenario.extractors.python_tests import PythonTestExtractor

    register(PythonTestExtractor())
    register(JsTestExtractor())


def _load_plugins() -> None:
    # Plugins are installed by the user, so loading them is a trust decision the user
    # already made; repository content can never register an extractor.
    for ep in entry_points(group="gitscenario.extractors"):
        obj = ep.load()
        instance = obj() if isinstance(obj, type) else obj
        if isinstance(instance, Extractor):
            register(instance)
