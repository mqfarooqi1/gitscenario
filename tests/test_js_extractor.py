from __future__ import annotations

import textwrap

from gitscenario.bir.models import Scenario
from gitscenario.extractors.base import RepoContext
from gitscenario.extractors.js_tests import JsTestExtractor, is_test_path

CTX = RepoContext(commit=None, package_json_deps=frozenset({"jest"}))


def extract(src: str, path: str = "src/a.test.ts", ctx: RepoContext = CTX) -> list[Scenario]:
    return JsTestExtractor().extract(path, textwrap.dedent(src), ctx).scenarios


def codes(sc: Scenario) -> set[str]:
    return {u.code for u in sc.uncertainties}


def test_accepts_test_and_spec_files_and_tests_dirs():
    assert is_test_path("src/a.test.ts")
    assert is_test_path("src/a.spec.jsx")
    assert is_test_path("lib/__tests__/queue.js")
    assert is_test_path("a.test.mts")
    assert not is_test_path("src/a.ts")
    assert not is_test_path("src/test.py")


def test_describe_nesting_hooks_and_matchers():
    [sc] = extract("""
        import { add } from "./math";
        describe("math", () => {
          beforeEach(() => { reset(); });
          describe("add", () => {
            it("adds two numbers", () => {
              expect(add(1, 2)).toBe(3);
              expect(add(0, 0)).not.toEqual(1);
            });
          });
        });
    """)
    assert sc.qualname == "math > add > adds two numbers"
    assert sc.suite == ["math", "add"]
    assert sc.framework == "jest"
    assert sc.language == "typescript"
    assert [(a.kind, a.actual, a.operator, a.expected, a.negated) for a in sc.assertions] == [
        ("equality", "add(1, 2)", "toBe", "3", False),
        ("equality", "add(0, 0)", "toEqual", "1", True),
    ]
    assert sc.subjects == ["./math#add"]
    [hook] = sc.preconditions
    assert hook.kind == "hook" and hook.description == "calls reset"


def test_vitest_detected_from_imports_and_modifiers():
    scs = extract(
        """
        import { test, expect } from "vitest";
        test.skip("a", () => { expect(1).toBe(1); });
        test.only("b", () => { expect(1).toBe(1); });
        test.todo("c");
        test.fails("d", () => { expect(1).toBe(2); });
        xit("e", () => {});
        test.skipIf(process.env.CI)("f", () => { expect(1).toBe(1); });
    """,
        ctx=RepoContext(commit=None),
    )
    assert {s.framework for s in scs} == {"vitest"}
    st = {s.title: s.status for s in scs}
    assert st["a"].skipped and st["b"].focused and st["c"].todo
    assert st["d"].expected_failure and st["e"].skipped
    assert st["f"].conditional == "skipIf(process.env.CI)"


def test_each_array_rows_are_expanded_with_titles():
    scs = extract("""
        test.each([[1, 1, 2], [2, 3, 5]])("add(%i, %i) -> %i", (a, b, expected) => {
          expect(a + b).toBe(expected);
        });
    """)
    assert [s.title for s in scs] == ["add(1, 1) -> 2", "add(2, 3) -> 5"]
    assert [(i.name, i.value) for i in scs[1].inputs] == [("a", "2"), ("b", "3"), ("expected", "5")]
    assert [s.param_id for s in scs] == ["0", "1"]


def test_each_object_rows_and_dollar_titles():
    scs = extract("""
        it.each([{ name: "ada", ok: true }])("user $name allowed: $ok", ({ name, ok }) => {
          expect(check(name)).toBe(ok);
        });
    """)
    assert scs[0].title == "user ada allowed: true"


def test_tagged_template_each_is_reported():
    [sc] = extract("""
        test.each`
          a    | b
          ${1} | ${2}
        `("adds $a", ({ a, b }) => { expect(a).toBeLessThan(b); });
    """)
    assert "each-dynamic" in codes(sc)


def test_exceptions_rejects_and_negated_throw():
    [sync, asynchronous, neg] = extract("""
        it("throws", () => { expect(() => parse("x")).toThrow(SyntaxError); });
        it("rejects", async () => { await expect(load()).rejects.toThrow("nope"); });
        it("does not throw", () => { expect(() => parse("1")).not.toThrow(); });
    """)
    assert [(x.exception, x.mechanism) for x in sync.exceptions] == [("SyntaxError", "toThrow")]
    assert [(x.exception, x.mechanism) for x in asynchronous.exceptions] == [
        ('"nope"', "rejects.toThrow")
    ]
    assert neg.exceptions == []
    assert neg.assertions[0].kind == "exception" and neg.assertions[0].negated


def test_node_assert_and_require_resolution():
    [sc] = extract(
        """
        const assert = require("node:assert");
        const { Queue } = require("../queue");
        test("queue", () => {
          const q = new Queue();
          assert.strictEqual(q.size(), 0);
          assert.throws(() => q.pop(), RangeError);
        });
    """,
        path="__tests__/queue.js",
    )
    assert sc.language == "javascript"
    assert [(a.kind, a.operator) for a in sc.assertions] == [("equality", "assert.strictEqual")]
    assert sc.exceptions[0].exception == "RangeError"
    assert sc.subjects == ["../queue#Queue"]


def test_dynamic_names_and_loop_generated_tests_are_reported():
    [sc] = extract("""
        for (const t of cases) {
          test(t.name, () => { expect(run(t.input)).toBe(t.out); });
        }
    """)
    assert {"dynamic-name", "generated-in-loop"} <= codes(sc)
    assert sc.title == "t.name"


def test_foreach_generated_tests_are_reported():
    [sc] = extract("""
        cases.forEach((c) => {
          it(`handles ${c}`, () => { expect(run(c)).toBeTruthy(); });
        });
    """)
    assert "generated-in-loop" in codes(sc)


def test_implicit_outcome_and_unresolved_callback():
    a, b = extract("""
        it("smoke", () => { run(); });
        it("named", namedCallback);
    """)
    assert "implicit-outcome" in codes(a)
    assert "callback-unresolved" in codes(b)


def test_tsx_and_generics_parse():
    [sc] = extract(
        """
        import { render } from "@testing-library/react";
        import { Button } from "./Button";
        it("renders", () => {
          const el = render(<Button label="x" />);
          const v = id<string>("a");
          expect(el.getByText("x")).toBeDefined();
        });
    """,
        path="src/Button.test.tsx",
    )
    assert sc.assertions[0].kind == "identity"
    assert "@testing-library/react#render" not in sc.subjects


def test_snapshot_and_call_matchers():
    [sc] = extract("""
        it("snap", () => {
          expect(fn).toHaveBeenCalledWith(1);
          expect(tree).toMatchSnapshot();
          expect(x).resolves.toBe(1);
        });
    """)
    assert [(a.kind, a.operator) for a in sc.assertions] == [
        ("call", "toHaveBeenCalledWith"),
        ("snapshot", "toMatchSnapshot"),
        ("equality", "resolves.toBe"),
    ]


def test_syntax_errors_degrade_gracefully():
    res = JsTestExtractor().extract("a.test.js", "it('x', () => { expect(1).toBe(1) ", CTX)
    assert any(d.code == "partial-parse" for d in res.diagnostics)
