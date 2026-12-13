"""Python adapter: pytest and unittest scenarios from the standard-library AST.

Supported: test functions and methods (pytest naming rules and unittest.TestCase),
``pytest.mark.parametrize`` (stacked, ``pytest.param``, explicit ``ids``), skip/skipif/
xfail marks and unittest skip decorators, plain ``assert`` statements, unittest
``assert*`` methods, mock ``assert_called*`` methods, ``pytest.raises``/``warns`` and
``assertRaises`` (context-manager and call forms), fixtures (parameters,
``usefixtures``, ``@pytest.fixture`` definitions) and import-resolved call targets.

Everything else is reported as an ``Uncertainty`` rather than guessed.
"""

from __future__ import annotations

import ast
import builtins
import itertools
import re
import sys
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from gitscenario.bir.canonical import make_evidence, make_span, stable_id
from gitscenario.bir.models import (
    Action,
    Assertion,
    AssertionKind,
    Diagnostic,
    EvidenceClass,
    EvidenceRef,
    ExceptionExpectation,
    InputParameter,
    Precondition,
    Scenario,
    ScenarioStatus,
    Uncertainty,
)
from gitscenario.extractors.base import FileResult, RepoContext

MAX_COMBINATIONS = 256
FRAMEWORK_MODULES = ("pytest", "_pytest", "unittest", "mock", "hypothesis", "pytest_mock")
BUILTIN_CALLS = frozenset(dir(builtins))

UNITTEST_ASSERTS: dict[str, tuple[AssertionKind, str, bool]] = {
    "assertEqual": ("equality", "==", False),
    "assertEquals": ("equality", "==", False),
    "assertNotEqual": ("equality", "==", True),
    "assertTrue": ("truthiness", "truthy", False),
    "assertFalse": ("truthiness", "truthy", True),
    "assertIs": ("identity", "is", False),
    "assertIsNot": ("identity", "is", True),
    "assertIsNone": ("identity", "is None", False),
    "assertIsNotNone": ("identity", "is None", True),
    "assertIn": ("membership", "in", False),
    "assertNotIn": ("membership", "in", True),
    "assertIsInstance": ("type", "isinstance", False),
    "assertNotIsInstance": ("type", "isinstance", True),
    "assertGreater": ("comparison", ">", False),
    "assertGreaterEqual": ("comparison", ">=", False),
    "assertLess": ("comparison", "<", False),
    "assertLessEqual": ("comparison", "<=", False),
    "assertAlmostEqual": ("approx", "almost-equal", False),
    "assertNotAlmostEqual": ("approx", "almost-equal", True),
    "assertRegex": ("other", "regex", False),
    "assertNotRegex": ("other", "regex", True),
    "assertCountEqual": ("equality", "count-equal", False),
    "assertDictEqual": ("equality", "==", False),
    "assertListEqual": ("equality", "==", False),
    "assertSetEqual": ("equality", "==", False),
    "assertTupleEqual": ("equality", "==", False),
    "assertSequenceEqual": ("equality", "==", False),
    "assertMultiLineEqual": ("equality", "==", False),
    "assertDictContainsSubset": ("membership", "subset", False),
}
UNARY_UNITTEST = frozenset({"assertTrue", "assertFalse", "assertIsNone", "assertIsNotNone"})
RAISES_CALLS = {
    "pytest.raises": "pytest.raises",
    "raises": "pytest.raises",
    "pytest.warns": "pytest.warns",
    "self.assertRaises": "assertRaises",
    "self.assertRaisesRegex": "assertRaisesRegex",
    "self.assertWarns": "assertWarns",
    "self.assertWarnsRegex": "assertWarnsRegex",
}
MOCK_ASSERT = re.compile(r"\.assert_(?:not_)?(?:any_)?(?:called|awaited)\w*$|\.assert_has_\w+$")
COMPARE_OPS: dict[type[ast.cmpop], tuple[AssertionKind, str, bool]] = {
    ast.Eq: ("equality", "==", False),
    ast.NotEq: ("equality", "==", True),
    ast.Lt: ("comparison", "<", False),
    ast.LtE: ("comparison", "<=", False),
    ast.Gt: ("comparison", ">", False),
    ast.GtE: ("comparison", ">=", False),
    ast.In: ("membership", "in", False),
    ast.NotIn: ("membership", "in", True),
    ast.Is: ("identity", "is", False),
    ast.IsNot: ("identity", "is", True),
}


def dotted(node: ast.AST) -> str | None:
    """'a.b.c' for Name/Attribute chains, else None."""
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
        return ".".join(reversed(parts))
    return None


def humanize(name: str) -> str:
    base = re.sub(r"^test_?", "", name)
    base = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", base)
    return base.replace("_", " ").strip() or name


def is_test_path(rel_path: str) -> bool:
    p = PurePosixPath(rel_path)
    if p.suffix != ".py":
        return False
    return p.name == "conftest.py" or p.name.startswith("test") or p.stem.endswith("_test")


@dataclass
class _Ctx:
    rel: str
    text: str
    lines: list[str]  # split exactly as the ast module counts lines
    raw_lines: list[bytes]  # the same lines as UTF-8, line endings kept
    commit: str | None
    imports: dict[str, str]
    module_is_unittest_only: bool


@dataclass
class _ParamSet:
    names: list[str]
    rows: list[tuple[list[str], str]]  # (values, id)


@dataclass
class _Marks:
    status: ScenarioStatus = field(default_factory=ScenarioStatus)
    paramsets: list[_ParamSet] = field(default_factory=list)
    usefixtures: list[str] = field(default_factory=list)
    uncertainties: list[Uncertainty] = field(default_factory=list)
    property_based: str | None = None


class PythonTestExtractor:
    name = "python-ast"

    def accepts(self, rel_path: str) -> bool:
        return is_test_path(rel_path)

    def extract(self, rel_path: str, text: str, ctx: RepoContext) -> FileResult:
        result = FileResult()
        try:
            tree = ast.parse(text, filename=rel_path, type_comments=False)
        except (SyntaxError, ValueError) as exc:
            result.diagnostics.append(
                Diagnostic(
                    severity="warning",
                    code="parse-error",
                    path=rel_path,
                    message=f"Python parse failed: {exc.__class__.__name__}: {exc}",
                )
            )
            return result
        imports = _collect_imports(tree)
        top_modules = {v.split(".")[0] for v in imports.values()}
        c = _Ctx(
            rel=rel_path,
            text=text,
            lines=_AST_LINE.split(text),
            raw_lines=[ln.encode("utf-8") for ln in _AST_LINE_KEEP.findall(text)],
            commit=ctx.commit,
            imports=imports,
            module_is_unittest_only="unittest" in top_modules and "pytest" not in top_modules,
        )
        result.fixtures.extend(_fixtures(tree, c))
        for node in tree.body:
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name.startswith(
                "test"
            ):
                result.scenarios.extend(
                    _scenarios_for(
                        node, c, suite=[], cls_marks=_Marks(), framework="pytest", setups=[]
                    )
                )
            elif isinstance(node, ast.ClassDef):
                result.scenarios.extend(_class_scenarios(node, c, suite=[], outer=_Marks()))
        result.is_test_file = bool(result.scenarios) or bool(result.fixtures)
        return result


# --------------------------------------------------------------------------- helpers


def _collect_imports(tree: ast.Module) -> dict[str, str]:
    out: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                if a.asname:
                    out[a.asname] = a.name
                else:
                    root = a.name.split(".")[0]
                    out[root] = root
        elif isinstance(node, ast.ImportFrom):
            mod = "." * node.level + (node.module or "")
            for a in node.names:
                if a.name == "*":
                    continue
                if not mod:
                    target = a.name
                elif mod.endswith("."):  # `from . import x` / `from .. import x`
                    target = f"{mod}{a.name}"
                else:
                    target = f"{mod}.{a.name}"
                out[a.asname or a.name] = target
    return out


def _resolve(callee: str, imports: dict[str, str]) -> str | None:
    root, _, rest = callee.partition(".")
    target = imports.get(root)
    if target is None:
        return None
    return f"{target}.{rest}" if rest else target


def _is_subject(resolved: str) -> bool:
    top = resolved.lstrip(".").split(".")[0]
    if resolved.startswith("."):
        return True  # relative import: inside the repository
    return top not in FRAMEWORK_MODULES and top not in sys.stdlib_module_names


# The ast module ends lines only at \r\n, \r and \n; str.splitlines() also splits at
# form feeds, U+2028 and others, which would shift every later line number.
_AST_LINE = re.compile(r"\r\n|\r|\n")
_AST_LINE_KEEP = re.compile(r"[^\r\n]*(?:\r\n|\r|\n)|[^\r\n]+$")


def _src(node: ast.AST, c: _Ctx) -> str:
    """Source text of a node; same result as ast.get_source_segment, without re-splitting
    the whole file on every call (which made large test files quadratic)."""
    start: int | None = getattr(node, "lineno", None)
    end: int | None = getattr(node, "end_lineno", None)
    col: int | None = getattr(node, "col_offset", None)
    end_col: int | None = getattr(node, "end_col_offset", None)
    if start is None or end is None or col is None or end_col is None or end > len(c.raw_lines):
        return ast.unparse(node)
    first, last = c.raw_lines[start - 1], c.raw_lines[end - 1]
    if start == end:
        return first[col:end_col].decode("utf-8", "replace")
    parts = [first[col:], *c.raw_lines[start : end - 1], last[:end_col]]
    return b"".join(parts).decode("utf-8", "replace")


def _span_text(c: _Ctx, start: int, end: int) -> str:
    return "\n".join(c.lines[start - 1 : end])


def _ev(node: ast.AST, c: _Ctx, method: str, start: int | None = None) -> EvidenceRef:
    s = start if start is not None else getattr(node, "lineno", 1)
    e = getattr(node, "end_lineno", None) or s
    span = make_span(c.rel, s, e, _span_text(c, s, e))
    return make_evidence(span, method, EvidenceClass.TEST_SPECIFIED, c.commit)


def _decorator_name(d: ast.expr) -> str:
    target = d.func if isinstance(d, ast.Call) else d
    return dotted(target) or ""


def _kw(call: ast.Call, name: str) -> ast.expr | None:
    for k in call.keywords:
        if k.arg == name:
            return k.value
    return None


def _auto_id(value: ast.expr, argname: str, index: int) -> str:
    if isinstance(value, ast.Constant) and isinstance(value.value, str | int | float | bool):
        return str(value.value)
    if isinstance(value, ast.Constant) and value.value is None:
        return "None"
    if (
        isinstance(value, ast.UnaryOp)
        and isinstance(value.op, ast.USub)
        and isinstance(value.operand, ast.Constant)
    ):
        return (
            f"-{value.operand.value}"
            if isinstance(value.operand.value, int | float)
            else f"{argname}{index}"
        )
    return f"{argname}{index}"


def _parse_parametrize(call: ast.Call, c: _Ctx, marks: _Marks) -> None:
    line = call.lineno
    if not call.args:
        marks.uncertainties.append(
            Uncertainty(
                code="param-unparsed",
                path=c.rel,
                line=line,
                message="parametrize call without arguments",
            )
        )
        return
    argnames_node = call.args[0]
    if isinstance(argnames_node, ast.Constant) and isinstance(argnames_node.value, str):
        names = [n.strip() for n in argnames_node.value.split(",") if n.strip()]
    elif isinstance(argnames_node, ast.List | ast.Tuple) and all(
        isinstance(e, ast.Constant) and isinstance(e.value, str) for e in argnames_node.elts
    ):
        names = [str(e.value) for e in argnames_node.elts if isinstance(e, ast.Constant)]
    else:
        marks.uncertainties.append(
            Uncertainty(
                code="param-dynamic",
                path=c.rel,
                line=line,
                message="parametrize argument names are not a literal; parameters not expanded",
            )
        )
        return
    values_node = call.args[1] if len(call.args) > 1 else _kw(call, "argvalues")
    if not isinstance(values_node, ast.List | ast.Tuple):
        marks.uncertainties.append(
            Uncertainty(
                code="param-dynamic",
                path=c.rel,
                line=line,
                message=f"parametrize values for {', '.join(names)} are computed at runtime "
                f"({_src(values_node, c) if values_node else 'missing'}); "
                "scenario not expanded",
            )
        )
        return
    ids_node = _kw(call, "ids")
    explicit_ids: list[str | None] | None = None
    if isinstance(ids_node, ast.List | ast.Tuple):
        explicit_ids = [
            str(e.value) if isinstance(e, ast.Constant) and e.value is not None else None
            for e in ids_node.elts
        ]
    elif ids_node is not None:
        marks.uncertainties.append(
            Uncertainty(
                code="param-ids-dynamic",
                path=c.rel,
                line=line,
                message="parametrize ids are computed by a function; ids approximated",
            )
        )
    rows: list[tuple[list[str], str]] = []
    for i, elt in enumerate(values_node.elts):
        row_id: str | None = None
        items: list[ast.expr]
        if isinstance(elt, ast.Call) and dotted(elt.func) in {"pytest.param", "param"}:
            items = list(elt.args)
            idn = _kw(elt, "id")
            if isinstance(idn, ast.Constant) and idn.value is not None:
                row_id = str(idn.value)
            marks_node = _kw(elt, "marks")
            if marks_node is not None:
                marks.uncertainties.append(
                    Uncertainty(
                        code="param-marks",
                        path=c.rel,
                        line=elt.lineno,
                        message=f"parameter set {i} carries its own marks: {_src(marks_node, c)}",
                    )
                )
        elif len(names) > 1 and isinstance(elt, ast.Tuple | ast.List):
            items = list(elt.elts)
        else:
            items = [elt]
        if explicit_ids is not None and i < len(explicit_ids) and explicit_ids[i] is not None:
            row_id = explicit_ids[i]
        if row_id is None:
            row_id = "-".join(
                _auto_id(v, names[j] if j < len(names) else "arg", i) for j, v in enumerate(items)
            )
        rows.append(([_src(v, c) for v in items], row_id))
    marks.paramsets.append(_ParamSet(names=names, rows=rows))


def _read_marks(decorators: Iterable[ast.expr], c: _Ctx, inherit: _Marks) -> _Marks:
    m = _Marks(
        status=inherit.status.model_copy(),
        paramsets=list(inherit.paramsets),
        usefixtures=list(inherit.usefixtures),
        uncertainties=list(inherit.uncertainties),
        property_based=inherit.property_based,
    )
    for d in decorators:
        name = _decorator_name(d)
        leaf = name.split(".")[-1]
        call = d if isinstance(d, ast.Call) else None
        if leaf == "parametrize" and call is not None:
            _parse_parametrize(call, c, m)
        elif leaf in {"skip", "skipTest"} and (
            "mark" in name or name.startswith("unittest") or name == "skip"
        ):
            m.status.skipped = True
        elif leaf in {"skipif", "skipIf", "skipUnless"} and call is not None:
            m.status.conditional = _src(call, c)
        elif leaf in {"xfail", "expectedFailure"}:
            m.status.expected_failure = True
        elif leaf == "usefixtures" and call is not None:
            m.usefixtures += [str(a.value) for a in call.args if isinstance(a, ast.Constant)]
        elif leaf == "given":
            m.property_based = _src(d, c)
    return m


def _fixtures(tree: ast.Module, c: _Ctx) -> list[Precondition]:
    out: list[Precondition] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        for d in node.decorator_list:
            if _decorator_name(d).split(".")[-1] != "fixture":
                continue
            fname = node.name
            if isinstance(d, ast.Call):
                n = _kw(d, "name")
                if isinstance(n, ast.Constant) and isinstance(n.value, str):
                    fname = n.value
            doc = ast.get_docstring(node)
            start = min([x.lineno for x in node.decorator_list] + [node.lineno])
            out.append(
                Precondition(
                    name=fname,
                    kind="fixture",
                    description=doc.strip().splitlines()[0] if doc else None,
                    evidence=_ev(node, c, "python-ast:fixture-def", start=start),
                )
            )
    return out


def _class_scenarios(
    node: ast.ClassDef, c: _Ctx, suite: list[str], outer: _Marks
) -> list[Scenario]:
    bases = [dotted(b) or "" for b in node.bases]
    is_unittest = any(b.endswith("TestCase") for b in bases)
    if not is_unittest and not node.name.startswith("Test"):
        return []
    if not is_unittest and any(
        isinstance(b, ast.FunctionDef) and b.name == "__init__" for b in node.body
    ):
        return []  # pytest refuses to collect classes with __init__
    cls_marks = _read_marks(node.decorator_list, c, outer)
    framework = "unittest" if is_unittest else "pytest"
    setups = [
        Precondition(
            name=f"{node.name}.{b.name}",
            kind="setup-method",
            evidence=_ev(b, c, "python-ast:setup-method"),
        )
        for b in node.body
        if isinstance(b, ast.FunctionDef | ast.AsyncFunctionDef)
        and b.name in {"setUp", "setUpClass", "asyncSetUp", "setup_method", "setup_class"}
    ]
    out: list[Scenario] = []
    for b in node.body:
        if isinstance(b, ast.FunctionDef | ast.AsyncFunctionDef) and b.name.startswith("test"):
            out.extend(_scenarios_for(b, c, [*suite, node.name], cls_marks, framework, setups))
        elif isinstance(b, ast.ClassDef) and not is_unittest:
            out.extend(_class_scenarios(b, c, [*suite, node.name], cls_marks))
    return out


def _scenarios_for(
    fn: ast.FunctionDef | ast.AsyncFunctionDef,
    c: _Ctx,
    suite: list[str],
    cls_marks: _Marks,
    framework: str,
    setups: list[Precondition],
) -> list[Scenario]:
    marks = _read_marks(fn.decorator_list, c, cls_marks)
    qualname = "::".join([*suite, fn.name])
    start = min([d.lineno for d in fn.decorator_list] + [fn.lineno])
    test_ev = _ev(fn, c, "python-ast:test-def", start=start)
    doc = ast.get_docstring(fn)
    body = _BodyVisitor(c)
    for stmt in fn.body:
        body.visit(stmt)

    param_names = {n for ps in marks.paramsets for n in ps.names}
    arg_names = [a.arg for a in [*fn.args.posonlyargs, *fn.args.args, *fn.args.kwonlyargs]]
    fixtures = [a for a in arg_names if a not in {"self", "cls"} and a not in param_names]
    preconditions = [Precondition(name=f, kind="fixture") for f in [*marks.usefixtures, *fixtures]]
    preconditions += setups

    uncertainties = list(marks.uncertainties) + body.uncertainties
    if marks.property_based:
        uncertainties.append(
            Uncertainty(
                code="property-based",
                path=c.rel,
                line=fn.lineno,
                message=f"inputs are generated by {marks.property_based}; concrete cases unknown",
            )
        )
    if not body.assertions and not body.exceptions:
        uncertainties.append(
            Uncertainty(
                code="implicit-outcome",
                path=c.rel,
                line=fn.lineno,
                message="no explicit assertion found; the test passes if the code completes "
                "without raising (or asserts inside helpers not analysed)",
            )
        )

    combos: list[list[tuple[_ParamSet, tuple[list[str], str]]]] = [[]]
    if marks.paramsets:
        sets = list(reversed(marks.paramsets))  # pytest: decorator nearest the def varies slowest
        total = 1
        for ps in sets:
            total *= max(len(ps.rows), 1)
        if total > MAX_COMBINATIONS:
            uncertainties.append(
                Uncertainty(
                    code="param-explosion",
                    path=c.rel,
                    line=fn.lineno,
                    message=f"{total} parameter combinations; not expanded "
                    f"(limit {MAX_COMBINATIONS})",
                )
            )
        else:
            combos = [
                list(zip(sets, prod, strict=True))
                for prod in itertools.product(*[ps.rows for ps in sets])
            ]

    framework_name = framework
    if framework == "pytest" and c.module_is_unittest_only and not suite:
        framework_name = "unittest"
    language_title = doc.strip().splitlines()[0] if doc else humanize(fn.name)
    out: list[Scenario] = []
    for combo in combos:
        inputs: list[InputParameter] = []
        ids: list[str] = []
        for ps, (values, rid) in combo:
            ids.append(rid)
            for n, v in zip(ps.names, values, strict=False):
                inputs.append(InputParameter(name=n, value=v, origin="parametrize"))
        param_id = "-".join(ids) if combo else None
        sid = stable_id("sc", "python", c.rel, qualname, param_id)
        title = f"{language_title} [{param_id}]" if param_id else language_title
        out.append(
            Scenario(
                id=sid,
                title=title,
                language="python",
                framework=framework_name,
                file=c.rel,
                qualname=qualname,
                suite=list(suite),
                param_id=param_id,
                description=doc,
                inputs=inputs,
                preconditions=preconditions,
                actions=body.actions,
                assertions=body.assertions,
                exceptions=body.exceptions,
                subjects=body.subjects(),
                status=marks.status,
                evidence=test_ev,
                uncertainties=uncertainties,
            )
        )
    return out


class _BodyVisitor(ast.NodeVisitor):
    def __init__(self, c: _Ctx) -> None:
        self.c = c
        self.assertions: list[Assertion] = []
        self.exceptions: list[ExceptionExpectation] = []
        self.actions: list[Action] = []
        self.uncertainties: list[Uncertainty] = []
        self._loop_depth = 0
        self._loop_noted = False

    def subjects(self) -> list[str]:
        seen: dict[str, None] = {}
        for a in self.actions:
            if a.resolved and _is_subject(a.resolved):
                seen.setdefault(a.resolved, None)
        return list(seen)

    # Nested definitions are not executed by the test body itself.
    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        if any(isinstance(n, ast.Assert) for n in ast.walk(node)):
            self.uncertainties.append(
                Uncertainty(
                    code="nested-def",
                    path=self.c.rel,
                    line=node.lineno,
                    message=f"assertions inside nested function {node.name!r} are not attributed",
                )
            )

    visit_AsyncFunctionDef = visit_FunctionDef  # type: ignore[assignment]

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        return None

    def _loop(self, node: ast.For | ast.While | ast.AsyncFor) -> None:
        self._loop_depth += 1
        self.generic_visit(node)
        self._loop_depth -= 1

    visit_For = _loop
    visit_AsyncFor = _loop
    visit_While = _loop

    def _note_loop(self, line: int) -> None:
        if self._loop_depth and not self._loop_noted:
            self._loop_noted = True
            self.uncertainties.append(
                Uncertainty(
                    code="assert-in-loop",
                    path=self.c.rel,
                    line=line,
                    message="assertions inside a loop run once per iteration; iteration data is "
                    "not expanded into separate scenarios",
                )
            )

    def _assertion(
        self,
        node: ast.AST,
        kind: AssertionKind,
        actual: str,
        operator: str,
        expected: str | None,
        negated: bool,
        method: str,
    ) -> None:
        ev = _ev(node, self.c, method)
        self.assertions.append(
            Assertion(
                id=stable_id("as", ev.id, len(self.assertions)),
                kind=kind,
                actual=actual,
                operator=operator,
                expected=expected,
                negated=negated,
                evidence=ev,
            )
        )

    def visit_Assert(self, node: ast.Assert) -> None:
        self._note_loop(node.lineno)
        t = node.test
        c = self.c
        if isinstance(t, ast.Compare) and len(t.ops) == 1:
            kind, op, neg = COMPARE_OPS.get(type(t.ops[0]), ("comparison", "?", False))
            right = t.comparators[0]
            if any(
                dotted(n.func) in {"pytest.approx", "approx"}
                for n in ast.walk(right)
                if isinstance(n, ast.Call)
            ):
                kind = "approx"
            self._assertion(
                node, kind, _src(t.left, c), op, _src(right, c), neg, "python-ast:assert"
            )
        elif isinstance(t, ast.Compare):
            self._assertion(
                node,
                "comparison",
                _src(t.left, c),
                "chained",
                _src(t, c),
                False,
                "python-ast:assert",
            )
        elif isinstance(t, ast.UnaryOp) and isinstance(t.op, ast.Not):
            self._assertion(
                node, "truthiness", _src(t.operand, c), "truthy", None, True, "python-ast:assert"
            )
        elif isinstance(t, ast.Call) and dotted(t.func) == "isinstance" and len(t.args) == 2:
            self._assertion(
                node,
                "type",
                _src(t.args[0], c),
                "isinstance",
                _src(t.args[1], c),
                False,
                "python-ast:assert",
            )
        else:
            self._assertion(
                node, "truthiness", _src(t, c), "truthy", None, False, "python-ast:assert"
            )
        self.generic_visit(node)

    def _exception(self, node: ast.Call, mechanism: str) -> None:
        c = self.c
        exc = (
            _src(node.args[0], c)
            if node.args
            else (
                _src(k.value, c)
                if (
                    k := next(
                        (k for k in node.keywords if k.arg in {"expected_exception", "exception"}),
                        None,
                    )
                )
                else "?"
            )
        )
        match_node = _kw(node, "match")
        if match_node is None and mechanism.endswith("Regex") and len(node.args) > 1:
            match_node = node.args[1]
        ev = _ev(node, c, f"python-ast:{mechanism}")
        self.exceptions.append(
            ExceptionExpectation(
                id=stable_id("ex", ev.id, len(self.exceptions)),
                exception=exc,
                match=_src(match_node, c) if match_node is not None else None,
                mechanism=mechanism,
                evidence=ev,
            )
        )

    def visit_With(self, node: ast.With | ast.AsyncWith) -> None:
        for item in node.items:
            ce = item.context_expr
            if isinstance(ce, ast.Call):
                name = dotted(ce.func) or ""
                if name in RAISES_CALLS:
                    self._note_loop(ce.lineno)
                    self._exception(ce, RAISES_CALLS[name])
                    for a in ce.args:
                        self.visit(a)
                    continue
            self.visit(ce)
        for stmt in node.body:
            self.visit(stmt)

    visit_AsyncWith = visit_With

    def visit_Call(self, node: ast.Call) -> None:
        c = self.c
        name = dotted(node.func)
        if name is None:
            self.generic_visit(node)
            return
        leaf = name.split(".")[-1]
        if name.startswith("self.") and leaf in UNITTEST_ASSERTS:
            self._note_loop(node.lineno)
            kind, op, neg = UNITTEST_ASSERTS[leaf]
            args = node.args
            actual = _src(args[0], c) if args else "?"
            expected: str | None
            if leaf in UNARY_UNITTEST:
                expected = "None" if "None" in leaf else None
            else:
                expected = _src(args[1], c) if len(args) > 1 else None
            self._assertion(node, kind, actual, op, expected, neg, f"python-ast:unittest-{leaf}")
        elif name in RAISES_CALLS and len(node.args) > 1 and not name.endswith("Regex"):
            # call form: pytest.raises(Exc, func, *args) / self.assertRaises(Exc, func, ...)
            self._note_loop(node.lineno)
            self._exception(node, RAISES_CALLS[name])
            self._action(dotted(node.args[1]) or _src(node.args[1], c), node.lineno)
        elif MOCK_ASSERT.search(name):
            self._note_loop(node.lineno)
            self._assertion(
                node,
                "call",
                name.rsplit(".", 1)[0],
                leaf,
                ", ".join(_src(a, c) for a in node.args) or None,
                "not" in leaf,
                "python-ast:mock-assert",
            )
        elif name in {"getattr", "eval", "exec"}:
            self.uncertainties.append(
                Uncertainty(
                    code="dynamic-call",
                    path=c.rel,
                    line=node.lineno,
                    message=f"dynamic dispatch via {name}(); call target not resolved",
                )
            )
        elif name not in BUILTIN_CALLS and not name.startswith(("pytest.", "self.assert")):
            self._action(name, node.lineno)
        self.generic_visit(node)

    def _action(self, callee: str, line: int) -> None:
        self.actions.append(
            Action(callee=callee, resolved=_resolve(callee, self.c.imports), line=line)
        )
