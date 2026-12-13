"""Behavioural Intermediate Representation (BIR) data model.

The BIR is the open, language-independent representation that every extractor
produces and every consumer (CLI, exports, viewer, comparison, future MCP server)
reads. The normative specification lives in docs/specifications/BIR.md; the JSON
Schema in schemas/ is generated from these models.

Design rules encoded here:

* Every behavioural claim carries an ``EvidenceRef`` with an explicit
  ``EvidenceClass``. Nothing is "verified" unless its class is ``observed``.
* Identifiers are deterministic hashes of structural identity, never random.
* Unknowns are first-class: ``Uncertainty`` records say what could not be
  resolved instead of silently guessing.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

BIR_VERSION = "0.1.0"


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EvidenceClass(StrEnum):
    """How strongly a behavioural claim is supported. Ordered strongest first."""

    OBSERVED = "observed"
    """Recorded through a real execution (Phase 3; never produced by static analysis)."""
    TEST_SPECIFIED = "test_specified"
    """Explicitly asserted in test code; the test was not necessarily executed."""
    DOCUMENTED = "documented"
    """Described in documentation or a specification."""
    STATICALLY_INFERRED = "statically_inferred"
    """Derived by a named static-analysis technique (for example call extraction)."""
    HYPOTHETICAL = "hypothetical"
    """Proposed by an AI model or counterfactual analysis. Never a fact."""
    UNKNOWN = "unknown"
    """Insufficient evidence."""


class SourceSpan(_Model):
    """A contiguous region of a source file, content-addressed by its text."""

    path: str = Field(description="POSIX path relative to the repository root.")
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)
    sha256: str = Field(description="SHA-256 of the exact, untruncated snippet text (UTF-8).")
    snippet: str = Field(description="Source text of the span, possibly truncated.")
    truncated: bool = False


class EvidenceRef(_Model):
    """A traceable pointer from a claim to the evidence that supports it."""

    id: str = Field(description="Content-addressed id: 'ev_' + hash of class, method and span.")
    evidence_class: EvidenceClass
    method: str = Field(description="Extraction technique, e.g. 'python-ast:assert'.")
    span: SourceSpan
    commit: str | None = Field(default=None, description="Git commit the span was read at.")


AssertionKind = Literal[
    "equality",
    "comparison",
    "membership",
    "identity",
    "type",
    "truthiness",
    "exception",
    "snapshot",
    "call",
    "approx",
    "other",
]


class Assertion(_Model):
    """One expected outcome stated by a test."""

    id: str
    kind: AssertionKind
    actual: str = Field(description="Source text of the value under test.")
    operator: str = Field(description="Operator or matcher, e.g. '==', 'toEqual'.")
    expected: str | None = Field(default=None, description="Source text of the expectation.")
    negated: bool = False
    evidence: EvidenceRef


class ExceptionExpectation(_Model):
    """A failure condition the test expects to be raised or rejected."""

    id: str
    exception: str = Field(description="Exception type or matcher argument as written.")
    match: str | None = Field(default=None, description="Message pattern, if any.")
    mechanism: str = Field(description="e.g. 'pytest.raises', 'assertRaises', 'toThrow'.")
    evidence: EvidenceRef


class InputParameter(_Model):
    name: str
    value: str = Field(description="Source text of the value.")
    origin: Literal["parametrize", "each-table", "fixture", "literal"]


class Precondition(_Model):
    """Setup the scenario depends on: a fixture, a hook or a setUp method."""

    name: str
    kind: Literal["fixture", "hook", "setup-method", "parameter"]
    description: str | None = None
    evidence: EvidenceRef | None = None


class Action(_Model):
    """A call made by the test body, in source order (statically inferred)."""

    callee: str = Field(description="Callee as written, e.g. 'client.post'.")
    resolved: str | None = Field(
        default=None, description="Import-resolved qualified name, when resolvable."
    )
    line: int


class Uncertainty(_Model):
    """Something the extractor could not establish. Never silently dropped."""

    code: str = Field(description="Stable machine-readable code, e.g. 'param-dynamic'.")
    message: str
    path: str | None = None
    line: int | None = None


class ScenarioStatus(_Model):
    skipped: bool = False
    expected_failure: bool = False
    todo: bool = False
    focused: bool = False
    conditional: str | None = Field(default=None, description="skipif/condition source text.")


class Scenario(_Model):
    """One behavioural scenario: a test case (or one parameterisation of it)."""

    id: str = Field(description="Stable id: 'sc_' + hash of language, path, qualname, param id.")
    title: str
    language: Literal["python", "javascript", "typescript"]
    framework: str = Field(description="e.g. 'pytest', 'unittest', 'jest', 'vitest'.")
    file: str
    qualname: str = Field(description="Test identity within the file, e.g. 'TestAuth::test_x'.")
    suite: list[str] = Field(default_factory=list, description="Enclosing describe/class names.")
    param_id: str | None = None
    description: str | None = Field(default=None, description="Docstring, verbatim.")
    inputs: list[InputParameter] = Field(default_factory=list)
    preconditions: list[Precondition] = Field(default_factory=list)
    actions: list[Action] = Field(default_factory=list)
    assertions: list[Assertion] = Field(default_factory=list)
    exceptions: list[ExceptionExpectation] = Field(default_factory=list)
    subjects: list[str] = Field(
        default_factory=list, description="Symbols the scenario exercises (statically inferred)."
    )
    status: ScenarioStatus = Field(default_factory=ScenarioStatus)
    evidence_class: EvidenceClass = EvidenceClass.TEST_SPECIFIED
    evidence: EvidenceRef = Field(description="The test definition itself.")
    uncertainties: list[Uncertainty] = Field(default_factory=list)


NodeType = Literal[
    "Scenario",
    "Test",
    "Function",
    "Assertion",
    "Exception",
    "Fixture",
    "Input",
    "File",
    "DocumentationClaim",
    "Commit",
]
EdgeType = Literal[
    "CALLS",
    "ASSERTS",
    "VALIDATES",
    "EXPECTS",
    "DEPENDS_ON",
    "DEFINED_IN",
    "DOCUMENTS",
    "CONFLICTS_WITH",
    "MAY_AFFECT",
    "IMPLEMENTS",
    "TRANSITIONS_TO",
]


class GraphNode(_Model):
    id: str
    type: NodeType
    label: str


class GraphEdge(_Model):
    source: str
    target: str
    type: EdgeType
    method: str = Field(description="Extraction methodology that produced the edge.")
    evidence_class: EvidenceClass
    evidence_id: str | None = None


class BehaviourGraph(_Model):
    nodes: list[GraphNode] = Field(default_factory=list)
    edges: list[GraphEdge] = Field(default_factory=list)


class SourceInfo(_Model):
    kind: Literal["local", "github", "git-ref"]
    location: str = Field(description="GitHub URL, or a local directory's name only.")
    commit: str | None = None
    ref: str | None = None
    dirty: bool | None = Field(default=None, description="Working tree had uncommitted changes.")


class Diagnostic(_Model):
    """A repository-level analysis limitation (parse failure, skipped file, ...)."""

    severity: Literal["info", "warning", "error"]
    code: str
    message: str
    path: str | None = None


class AtlasStats(_Model):
    files_scanned: int = 0
    test_files: int = 0
    scenarios: int = 0
    assertions: int = 0
    exception_expectations: int = 0
    scenarios_without_assertions: int = 0
    uncertainties: int = 0
    by_framework: dict[str, int] = Field(default_factory=dict)


class Atlas(_Model):
    """A behavioural atlas: the complete BIR document for one repository revision."""

    bir_version: str = BIR_VERSION
    generator: str
    source: SourceInfo
    content_hash: str = Field(
        default="", description="SHA-256 of the canonical document excluding this field."
    )
    scenarios: list[Scenario] = Field(default_factory=list)
    graph: BehaviourGraph = Field(default_factory=BehaviourGraph)
    diagnostics: list[Diagnostic] = Field(default_factory=list)
    stats: AtlasStats = Field(default_factory=AtlasStats)
