"""JavaScript/TypeScript adapter: Jest, Vitest and describe/it-compatible tests via Tree-sitter.

Supported: ``describe``/``suite`` nesting, ``it``/``test`` with ``.skip``/``.only``/
``.todo``/``.concurrent``/``.fails``, ``x``/``f`` prefixes, ``.skipIf``/``.runIf``,
``.each`` with array-literal tables (``%s``/``%d``/``%i``/``%p``/``%#``/``$key`` title
formatting), ``beforeEach``/``beforeAll`` hooks as preconditions, ``expect`` matcher
chains (``not``/``resolves``/``rejects``), Node/Chai ``assert.*`` calls, thrown-error
expectations and import-resolved call targets.

Tagged-template ``each`` tables, computed test names and dynamically generated tests
are reported as uncertainties rather than guessed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import cache
from pathlib import PurePosixPath

import tree_sitter_javascript as ts_js
import tree_sitter_typescript as ts_ts
from tree_sitter import Language, Node, Parser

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

TEST_BASES = {"it", "test", "fit", "xit", "xtest", "ftest"}
DESCRIBE_BASES = {"describe", "fdescribe", "xdescribe", "suite", "context"}
HOOK_BASES = {"beforeEach", "beforeAll", "before", "afterEach", "afterAll", "after"}
SETUP_HOOKS = {"beforeEach", "beforeAll", "before"}
MAX_EACH_ROWS = 256
TEST_SUFFIX = re.compile(r"\.(test|spec)\.[cm]?[jt]sx?$")
FRAMEWORK_PACKAGES = (
    "vitest",
    "jest",
    "@jest/",
    "@vitest/",
    "mocha",
    "chai",
    "node:",
    "assert",
    "@testing-library/",
    "sinon",
    "expect",
    "msw",
    "supertest",
    "nock",
)

MATCHERS: dict[str, AssertionKind] = {
    "toBe": "equality",
    "toEqual": "equality",
    "toStrictEqual": "equality",
    "toHaveLength": "equality",
    "equal": "equality",
    "equals": "equality",
    "eql": "equality",
    "toBeCloseTo": "approx",
    "closeTo": "approx",
    "toMatchObject": "membership",
    "toHaveProperty": "membership",
    "toContain": "membership",
    "toContainEqual": "membership",
    "include": "membership",
    "contain": "membership",
    "toBeInstanceOf": "type",
    "instanceOf": "type",
    "toBeTypeOf": "type",
    "a": "type",
    "an": "type",
    "toBeTruthy": "truthiness",
    "toBeFalsy": "truthiness",
    "toBeNull": "identity",
    "toBeUndefined": "identity",
    "toBeDefined": "identity",
    "toBeNaN": "identity",
    "toBeGreaterThan": "comparison",
    "toBeGreaterThanOrEqual": "comparison",
    "toBeLessThan": "comparison",
    "toBeLessThanOrEqual": "comparison",
    "above": "comparison",
    "below": "comparison",
    "toMatchSnapshot": "snapshot",
    "toMatchInlineSnapshot": "snapshot",
    "toMatchFileSnapshot": "snapshot",
    "toHaveBeenCalled": "call",
    "toHaveBeenCalledTimes": "call",
    "toHaveBeenCalledWith": "call",
    "toHaveBeenLastCalledWith": "call",
    "toHaveBeenNthCalledWith": "call",
    "toBeCalled": "call",
    "toBeCalledWith": "call",
    "toHaveReturned": "call",
    "toHaveReturnedWith": "call",
    "toHaveBeenCalledOnce": "call",
}
ASSERT_FUNCS: dict[str, tuple[AssertionKind, bool]] = {
    "equal": ("equality", False),
    "strictEqual": ("equality", False),
    "deepEqual": ("equality", False),
    "deepStrictEqual": ("equality", False),
    "notEqual": ("equality", True),
    "notStrictEqual": ("equality", True),
    "notDeepEqual": ("equality", True),
    "notDeepStrictEqual": ("equality", True),
    "ok": ("truthiness", False),
    "isTrue": ("truthiness", False),
    "isFalse": ("truthiness", True),
    "isOk": ("truthiness", False),
    "isNull": ("identity", False),
    "isUndefined": ("identity", False),
    "isDefined": ("identity", False),
    "match": ("other", False),
    "include": ("membership", False),
    "instanceOf": ("type", False),
    "typeOf": ("type", False),
    "lengthOf": ("equality", False),
}


def is_test_path(rel_path: str) -> bool:
    p = PurePosixPath(rel_path)
    if p.suffix not in {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".mts", ".cts"}:
        return False
    return bool(TEST_SUFFIX.search(p.name)) or "__tests__" in p.parts


@cache
def _parser(kind: str) -> Parser:
    if kind == "tsx":
        lang = Language(ts_ts.language_tsx())
    elif kind == "ts":
        lang = Language(ts_ts.language_typescript())
    else:
        lang = Language(ts_js.language())
    return Parser(lang)


def _t(node: Node | None) -> str:
    if node is None or node.text is None:
        return ""
    return node.text.decode("utf-8", errors="replace")


def _line(node: Node) -> int:
    return node.start_point[0] + 1


def _chain(node: Node) -> list[str] | None:
    """['it', 'skip'] for it.skip; None when the callee is not a plain name chain."""
    parts: list[str] = []
    while node.type == "member_expression":
        prop = node.child_by_field_name("property")
        obj = node.child_by_field_name("object")
        if prop is None or obj is None:
            return None
        parts.append(_t(prop))
        node = obj
    if node.type in {"identifier", "this"}:
        parts.append(_t(node))
        return list(reversed(parts))
    return None


def _args(call: Node) -> list[Node]:
    a = call.child_by_field_name("arguments")
    if a is None:
        return []
    return [ch for ch in a.named_children if ch.type != "comment"]


def _string_value(node: Node) -> str | None:
    if node.type == "string":
        return "".join(
            _t(ch)
            for ch in node.named_children
            if ch.type in {"string_fragment", "escape_sequence"}
        )
    if node.type == "template_string" and not any(
        ch.type == "template_substitution" for ch in node.named_children
    ):
        return _t(node)[1:-1]
    return None


@dataclass
class _ApiCall:
    kind: str  # describe | test | hook
    base: str
    modifiers: list[str]
    name_node: Node | None
    callback: Node | None
    each_table: Node | None = None
    condition: str | None = None


def _classify(call: Node) -> _ApiCall | None:
    fn = call.child_by_field_name("function")
    if fn is None:
        return None
    each_table: Node | None = None
    condition: str | None = None
    if fn.type == "call_expression":
        inner_fn = fn.child_by_field_name("function")
        chain = _chain(inner_fn) if inner_fn is not None else None
        if not chain or chain[-1] not in {"each", "skipIf", "runIf", "for"}:
            return None
        inner_args = _args(fn)
        if chain[-1] in {"each", "for"}:
            each_table = inner_args[0] if inner_args else None
            if each_table is None:
                tmpl = fn.child_by_field_name("arguments")
                each_table = tmpl if tmpl is not None and tmpl.type == "template_string" else None
        else:
            condition = f"{chain[-1]}({', '.join(_t(a) for a in inner_args)})"
    else:
        chain = _chain(fn)
        if not chain:
            return None
    base = chain[0]
    if base in TEST_BASES:
        kind = "test"
    elif base in DESCRIBE_BASES:
        kind = "describe"
    elif base in HOOK_BASES and len(chain) == 1:
        kind = "hook"
    else:
        return None
    args = _args(call)
    callback = next(
        (
            a
            for a in reversed(args)
            if a.type in {"arrow_function", "function_expression", "function"}
        ),
        None,
    )
    name_node = args[0] if args and kind != "hook" else None
    return _ApiCall(
        kind=kind,
        base=base,
        modifiers=chain[1:],
        name_node=name_node,
        callback=callback,
        each_table=each_table,
        condition=condition,
    )


@dataclass
class _Ctx:
    rel: str
    lines: list[str]
    commit: str | None
    language: str
    framework: str
    imports: dict[str, str]
    uncertainties_file: list[Uncertainty] = field(default_factory=list)


def _ev(node: Node, c: _Ctx, method: str) -> EvidenceRef:
    s, e = node.start_point[0] + 1, node.end_point[0] + 1
    span = make_span(c.rel, s, e, "\n".join(c.lines[s - 1 : e]))
    return make_evidence(span, method, EvidenceClass.TEST_SPECIFIED, c.commit)


def _imports(root: Node) -> dict[str, str]:
    out: dict[str, str] = {}
    stack = [root]
    while stack:
        n = stack.pop()
        if n.type == "import_statement":
            src_node = n.child_by_field_name("source")
            src = _string_value(src_node) if src_node is not None else None
            if src is None:
                continue
            for clause in n.named_children:
                if clause.type != "import_clause":
                    continue
                for ch in clause.named_children:
                    if ch.type == "identifier":
                        out[_t(ch)] = f"{src}#default"
                    elif ch.type == "namespace_import":
                        ids = [x for x in ch.named_children if x.type == "identifier"]
                        if ids:
                            out[_t(ids[0])] = src
                    elif ch.type == "named_imports":
                        for spec in ch.named_children:
                            if spec.type != "import_specifier":
                                continue
                            name = spec.child_by_field_name("name")
                            alias = spec.child_by_field_name("alias")
                            local = alias if alias is not None else name
                            out[_t(local)] = f"{src}#{_t(name)}"
            continue
        if n.type == "variable_declarator":
            value = n.child_by_field_name("value")
            if (
                value is not None
                and value.type == "call_expression"
                and _t(value.child_by_field_name("function")) == "require"
            ):
                rargs = _args(value)
                src = _string_value(rargs[0]) if rargs else None
                target = n.child_by_field_name("name")
                if src is not None and target is not None:
                    if target.type == "identifier":
                        out[_t(target)] = src
                    elif target.type == "object_pattern":
                        for prop in target.named_children:
                            key = prop.child_by_field_name("key") or prop
                            val = prop.child_by_field_name("value") or key
                            out[_t(val)] = f"{src}#{_t(key)}"
        stack.extend(n.named_children)
    return out


def _detect_framework(imports: dict[str, str], ctx: RepoContext) -> str:
    sources = {v.split("#")[0] for v in imports.values()}
    if "vitest" in sources:
        return "vitest"
    if "@jest/globals" in sources:
        return "jest"
    if "node:test" in sources:
        return "node:test"
    deps = ctx.package_json_deps
    if "vitest" in deps:
        return "vitest"
    if "jest" in deps or any(d.startswith("@jest/") for d in deps):
        return "jest"
    if "mocha" in deps:
        return "mocha"
    return "jest-compatible"


def _is_subject(resolved: str) -> bool:
    src = resolved.split("#")[0]
    if src.startswith((".", "/", "~", "@/", "#")):
        return True
    return not any(src == p.rstrip("/") or src.startswith(p) for p in FRAMEWORK_PACKAGES)


class JsTestExtractor:
    name = "js-tree-sitter"

    def accepts(self, rel_path: str) -> bool:
        return is_test_path(rel_path)

    def extract(self, rel_path: str, text: str, ctx: RepoContext) -> FileResult:
        result = FileResult()
        suffix = PurePosixPath(rel_path).suffix
        kind = "tsx" if suffix == ".tsx" else "ts" if suffix in {".ts", ".mts", ".cts"} else "js"
        try:
            tree = _parser(kind).parse(text.encode("utf-8"))
        except Exception as exc:  # tree-sitter itself failing is an analysis limitation
            result.diagnostics.append(
                Diagnostic(
                    severity="warning",
                    code="parse-error",
                    path=rel_path,
                    message=f"Tree-sitter parse failed: {exc}",
                )
            )
            return result
        root = tree.root_node
        if root.has_error:
            result.diagnostics.append(
                Diagnostic(
                    severity="info",
                    code="partial-parse",
                    path=rel_path,
                    message="file contains syntax Tree-sitter could not parse; "
                    "scenarios in affected regions may be missing",
                )
            )
        imports = _imports(root)
        c = _Ctx(
            rel=rel_path,
            lines=[ln.removesuffix("\r") for ln in text.split("\n")],
            commit=ctx.commit,
            language="typescript" if kind in {"ts", "tsx"} else "javascript",
            framework=_detect_framework(imports, ctx),
            imports=imports,
        )
        _visit_scope(root, c, suite=[], hooks=[], inherited=ScenarioStatus(), out=result.scenarios)
        result.is_test_file = bool(result.scenarios)
        return result


def _scope_hooks(body: Node, c: _Ctx) -> list[Precondition]:
    hooks: list[Precondition] = []
    for stmt in body.named_children:
        if stmt.type != "expression_statement":
            continue
        expr = stmt.named_children[0] if stmt.named_children else None
        if expr is None or expr.type != "call_expression":
            continue
        api = _classify(expr)
        if api and api.kind == "hook" and api.base in SETUP_HOOKS:
            hooks.append(
                Precondition(
                    name=api.base,
                    kind="hook",
                    description=_hook_summary(api.callback),
                    evidence=_ev(expr, c, "tree-sitter:hook"),
                )
            )
    return hooks


def _hook_summary(cb: Node | None) -> str | None:
    if cb is None:
        return None
    body = cb.child_by_field_name("body")
    if body is None:
        return None
    calls: list[str] = []
    stack = [body]
    while stack and len(calls) < 5:
        n = stack.pop(0)
        if n.type == "call_expression":
            fn = n.child_by_field_name("function")
            ch = _chain(fn) if fn is not None else None
            if ch:
                calls.append(".".join(ch))
        stack.extend(n.named_children)
    return ("calls " + ", ".join(dict.fromkeys(calls))) if calls else None


def _apply_modifiers(status: ScenarioStatus, api: _ApiCall) -> ScenarioStatus:
    s = status.model_copy()
    mods = set(api.modifiers)
    if api.base.startswith("x") or "skip" in mods:
        s.skipped = True
    if (api.base.startswith("f") and api.base not in {"for"}) or "only" in mods:
        s.focused = True
    if "todo" in mods:
        s.todo = True
    if "fails" in mods or "failing" in mods:
        s.expected_failure = True
    if api.condition:
        s.conditional = api.condition
    return s


def _visit_scope(
    scope: Node,
    c: _Ctx,
    suite: list[str],
    hooks: list[Precondition],
    inherited: ScenarioStatus,
    out: list[Scenario],
) -> None:
    all_hooks = hooks + _scope_hooks(scope, c)
    stack = list(reversed(scope.named_children))
    while stack:
        n = stack.pop()
        if n.type == "call_expression":
            api = _classify(n)
            if api is not None and api.kind == "describe":
                name = _name_text(api, c, n)
                status = _apply_modifiers(inherited, api)
                body = api.callback.child_by_field_name("body") if api.callback else None
                if api.each_table is not None:
                    c.uncertainties_file.append(
                        Uncertainty(
                            code="each-describe",
                            path=c.rel,
                            line=_line(n),
                            message="describe.each tables are not expanded; inner scenarios are "
                            "listed once",
                        )
                    )
                if body is not None:
                    _visit_scope(body, c, [*suite, name], all_hooks, status, out)
                continue
            if api is not None and api.kind == "test":
                out.extend(_test_scenarios(n, api, c, suite, all_hooks, inherited))
                continue
            if api is not None and api.kind == "hook":
                continue
        stack.extend(reversed(n.named_children))


LOOP_TYPES = {"for_statement", "for_in_statement", "while_statement", "do_statement"}
ITERATOR_METHODS = {"forEach", "map", "flatMap"}


def _enclosing_loop(call: Node) -> str | None:
    """Describe the nearest loop (statement or iterator callback) around a test call."""
    node = call.parent
    while node is not None:
        if node.type in LOOP_TYPES:
            head = _t(node).split("{", 1)[0].strip()
            return head[:80]
        if node.type == "call_expression":
            fn = node.child_by_field_name("function")
            if fn is not None and fn.type == "member_expression":
                prop = fn.child_by_field_name("property")
                if _t(prop) in ITERATOR_METHODS:
                    return _t(fn)[:80]
            api = _classify(node)
            if api is not None and api.kind == "describe":
                node = node.parent
                continue
        node = node.parent
    return None


def _name_text(api: _ApiCall, c: _Ctx, call: Node) -> str:
    if api.name_node is None:
        return "(unnamed)"
    value = _string_value(api.name_node)
    if value is not None:
        return value
    return _t(api.name_node)


def _format_each_title(
    template: str, values: list[str], obj: dict[str, str] | None, index: int
) -> str:
    vals = iter(values)

    def pct(m: re.Match[str]) -> str:
        spec = m.group(1)
        if spec == "%":
            return "%"
        if spec == "#":
            return str(index)
        return next(vals, m.group(0))

    title = re.sub(r"%([sdifjopP#%])", pct, template)
    if obj:
        title = re.sub(r"\$([A-Za-z_][\w.]*)", lambda m: obj.get(m.group(1), m.group(0)), title)
    return title


def _literal_display(node: Node) -> str:
    sv = _string_value(node)
    return sv if sv is not None else _t(node)


def _test_scenarios(
    call: Node,
    api: _ApiCall,
    c: _Ctx,
    suite: list[str],
    hooks: list[Precondition],
    inherited: ScenarioStatus,
) -> list[Scenario]:
    name = _name_text(api, c, call)
    status = _apply_modifiers(inherited, api)
    uncertainties: list[Uncertainty] = list(c.uncertainties_file)
    c.uncertainties_file.clear()
    if api.name_node is not None and _string_value(api.name_node) is None:
        uncertainties.append(
            Uncertainty(
                code="dynamic-name",
                path=c.rel,
                line=_line(call),
                message=f"test name is computed ({_t(api.name_node)}); title shown as source text",
            )
        )
    loop = _enclosing_loop(call)
    if loop is not None:
        uncertainties.append(
            Uncertainty(
                code="generated-in-loop",
                path=c.rel,
                line=_line(call),
                message=f"test is registered inside a loop ({loop}); this scenario stands for "
                "every generated case, whose count and inputs are only known at runtime",
            )
        )
    body = api.callback.child_by_field_name("body") if api.callback else None
    analysis = _BodyAnalysis(c)
    if body is not None:
        analysis.walk(body)
    elif not status.todo:
        uncertainties.append(
            Uncertainty(
                code="callback-unresolved",
                path=c.rel,
                line=_line(call),
                message="test callback is not an inline function; its body was not analysed",
            )
        )
    uncertainties += analysis.uncertainties
    if body is not None and not analysis.assertions and not analysis.exceptions:
        uncertainties.append(
            Uncertainty(
                code="implicit-outcome",
                path=c.rel,
                line=_line(call),
                message="no explicit assertion found; the test passes if it completes without "
                "throwing (or asserts inside helpers not analysed)",
            )
        )

    qualname = " > ".join([*suite, name])
    test_ev = _ev(call, c, "tree-sitter:test-call")
    rows: list[tuple[str | None, str, list[InputParameter]]] = [(None, name, [])]
    if api.each_table is not None:
        rows = _each_rows(api, c, call, name, uncertainties) or rows
    out: list[Scenario] = []
    subjects = analysis.subjects()
    for param_id, title, inputs in rows:
        out.append(
            Scenario(
                id=stable_id("sc", c.language, c.rel, qualname, param_id),
                title=title,
                language="typescript" if c.language == "typescript" else "javascript",
                framework=c.framework,
                file=c.rel,
                qualname=qualname,
                suite=list(suite),
                param_id=param_id,
                inputs=inputs,
                preconditions=list(hooks),
                actions=analysis.actions,
                assertions=analysis.assertions,
                exceptions=analysis.exceptions,
                subjects=subjects,
                status=status,
                evidence=test_ev,
                uncertainties=uncertainties,
            )
        )
    return out


def _each_rows(
    api: _ApiCall, c: _Ctx, call: Node, name: str, uncertainties: list[Uncertainty]
) -> list[tuple[str | None, str, list[InputParameter]]]:
    table = api.each_table
    if table is None:
        return []
    if table.type != "array":
        uncertainties.append(
            Uncertainty(
                code="each-dynamic",
                path=c.rel,
                line=_line(call),
                message="each table is not an array literal (tagged template or computed); "
                "listed as a single scenario",
            )
        )
        return []
    params: list[str] = []
    if api.callback is not None:
        fp = api.callback.child_by_field_name("parameters")
        if fp is not None:
            params = [_t(p) for p in fp.named_children]
        elif (single := api.callback.child_by_field_name("parameter")) is not None:
            params = [_t(single)]
    elements = [e for e in table.named_children if e.type != "comment"]
    if len(elements) > MAX_EACH_ROWS:
        uncertainties.append(
            Uncertainty(
                code="param-explosion",
                path=c.rel,
                line=_line(call),
                message=f"{len(elements)} each rows; not expanded (limit {MAX_EACH_ROWS})",
            )
        )
        return []
    rows: list[tuple[str | None, str, list[InputParameter]]] = []
    for i, el in enumerate(elements):
        obj: dict[str, str] | None = None
        if el.type == "array":
            items = [x for x in el.named_children if x.type != "comment"]
            values = [_literal_display(x) for x in items]
            names = [params[j] if j < len(params) else f"arg{j}" for j in range(len(items))]
        elif el.type == "object":
            obj = {}
            for pair in el.named_children:
                if pair.type == "pair":
                    k = pair.child_by_field_name("key")
                    v = pair.child_by_field_name("value")
                    if k is not None and v is not None:
                        key = _string_value(k) or _t(k)
                        obj[key] = _literal_display(v)
            values = list(obj.values())
            names = list(obj.keys())
        else:
            values = [_literal_display(el)]
            names = [params[0] if params else "arg0"]
        title = _format_each_title(name, values, obj, i)
        inputs = [
            InputParameter(name=n, value=v, origin="each-table")
            for n, v in zip(names, values, strict=False)
        ]
        rows.append((str(i), title, inputs))
    return rows


class _BodyAnalysis:
    def __init__(self, c: _Ctx) -> None:
        self.c = c
        self.assertions: list[Assertion] = []
        self.exceptions: list[ExceptionExpectation] = []
        self.actions: list[Action] = []
        self.uncertainties: list[Uncertainty] = []
        self._consumed: set[tuple[int, int]] = set()

    def subjects(self) -> list[str]:
        seen: dict[str, None] = {}
        for a in self.actions:
            if a.resolved and _is_subject(a.resolved):
                seen.setdefault(a.resolved, None)
        return list(seen)

    def walk(self, body: Node) -> None:
        stack = [body]
        while stack:
            n = stack.pop()
            if n.type in {"function_declaration", "class_declaration"}:
                continue
            if n.type == "call_expression" and (n.start_byte, n.end_byte) not in self._consumed:
                self._call(n)
            elif n.type == "new_expression":
                ctor = n.child_by_field_name("constructor")
                chain = _chain(ctor) if ctor is not None else None
                if chain:
                    self._record(chain, n, prefix="new ")
            stack.extend(reversed(n.named_children))

    def _record(self, chain: list[str], node: Node, prefix: str = "") -> None:
        root = chain[0]
        resolved: str | None = None
        if root in self.c.imports:
            target = self.c.imports[root]
            rest = ".".join(chain[1:])
            resolved = f"{target}.{rest}" if rest else target
        self.actions.append(
            Action(callee=prefix + ".".join(chain), resolved=resolved, line=_line(node))
        )

    def _call(self, call: Node) -> None:
        fn = call.child_by_field_name("function")
        if fn is None:
            return
        if fn.type == "member_expression" and self._expect_chain(call, fn):
            return
        chain = _chain(fn)
        if chain is None:
            return
        callee = ".".join(chain)
        if chain[0] == "assert" and (
            len(chain) == 1
            or chain[-1] in ASSERT_FUNCS
            or chain[-1] in {"throws", "rejects", "doesNotThrow"}
        ):
            self._node_assert(call, chain)
            return
        if chain[0] in {"expect", "vi", "jest"} or chain[0] in TEST_BASES | HOOK_BASES:
            return
        if callee in {
            "require",
            "setTimeout",
            "Promise.resolve",
            "Promise.all",
            "JSON.stringify",
            "JSON.parse",
            "console.log",
            "Object.keys",
            "Array.from",
            "String",
            "Number",
        }:
            return
        self._record(chain, call)

    def _expect_chain(self, call: Node, fn: Node) -> bool:
        matcher_node = fn.child_by_field_name("property")
        obj = fn.child_by_field_name("object")
        modifiers: list[str] = []
        while obj is not None and obj.type == "member_expression":
            modifiers.append(_t(obj.child_by_field_name("property")))
            obj = obj.child_by_field_name("object")
        if obj is None or obj.type != "call_expression":
            return False
        efn = obj.child_by_field_name("function")
        if _t(efn) not in {"expect", "expect.soft", "expect.poll", "assert", "chai.expect"}:
            return False
        self._consumed.add((obj.start_byte, obj.end_byte))
        matcher = _t(matcher_node)
        modifiers.reverse()
        negated = "not" in modifiers
        eargs = _args(obj)
        actual = _t(eargs[0]) if eargs else "?"
        margs = _args(call)
        expected = ", ".join(_t(a) for a in margs) or None
        ev = _ev(call, self.c, "tree-sitter:expect")
        is_throw = matcher.startswith("toThrow") or matcher in {"throw", "throws"}
        if is_throw or ("rejects" in modifiers and matcher in {"toBeInstanceOf", "toMatchObject"}):
            mech = ("rejects." if "rejects" in modifiers else "") + matcher
            if negated:
                self.assertions.append(
                    Assertion(
                        id=stable_id("as", ev.id, len(self.assertions)),
                        kind="exception",
                        actual=actual,
                        operator=mech,
                        expected=expected,
                        negated=True,
                        evidence=ev,
                    )
                )
            else:
                self.exceptions.append(
                    ExceptionExpectation(
                        id=stable_id("ex", ev.id, len(self.exceptions)),
                        exception=expected or "any error",
                        match=None,
                        mechanism=mech,
                        evidence=ev,
                    )
                )
            return True
        kind = MATCHERS.get(matcher, "other")
        op = ".".join([m for m in modifiers if m != "not"] + [matcher])
        self.assertions.append(
            Assertion(
                id=stable_id("as", ev.id, len(self.assertions)),
                kind=kind,
                actual=actual,
                operator=op,
                expected=expected,
                negated=negated,
                evidence=ev,
            )
        )
        return True

    def _node_assert(self, call: Node, chain: list[str]) -> None:
        args = _args(call)
        ev = _ev(call, self.c, "tree-sitter:assert")
        fname = chain[-1] if len(chain) > 1 else "ok"
        if fname in {"throws", "rejects"}:
            exc = _t(args[1]) if len(args) > 1 else "any error"
            self.exceptions.append(
                ExceptionExpectation(
                    id=stable_id("ex", ev.id, len(self.exceptions)),
                    exception=exc,
                    match=None,
                    mechanism=f"assert.{fname}",
                    evidence=ev,
                )
            )
            return
        kind, neg = ASSERT_FUNCS.get(fname, ("other", False))
        if fname == "doesNotThrow":
            kind, neg = "exception", True
        actual = _t(args[0]) if args else "?"
        expected = _t(args[1]) if len(args) > 1 and kind not in {"truthiness"} else None
        self.assertions.append(
            Assertion(
                id=stable_id("as", ev.id, len(self.assertions)),
                kind=kind,
                actual=actual,
                operator=f"assert.{fname}",
                expected=expected,
                negated=neg,
                evidence=ev,
            )
        )
