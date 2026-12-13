from __future__ import annotations

import textwrap

from gitscenario.bir.models import Scenario
from gitscenario.extractors.base import RepoContext
from gitscenario.extractors.python_tests import PythonTestExtractor, is_test_path

CTX = RepoContext(commit="abc123")


def extract(src: str, path: str = "tests/test_x.py") -> list[Scenario]:
    res = PythonTestExtractor().extract(path, textwrap.dedent(src), CTX)
    return res.scenarios


def codes(sc: Scenario) -> set[str]:
    return {u.code for u in sc.uncertainties}


def test_accepts_pytest_and_unittest_file_names():
    assert is_test_path("tests/test_a.py")
    assert is_test_path("pkg/a_test.py")
    assert is_test_path("conftest.py")
    assert not is_test_path("pkg/module.py")
    assert not is_test_path("tests/test_a.txt")


def test_plain_assert_comparison_and_import_resolution():
    [sc] = extract("""
        from shop.cart import total
        def test_total():
            \"\"\"Totals add up.\"\"\"
            assert total([1, 2]) == 3
    """)
    assert sc.title == "Totals add up."
    assert sc.framework == "pytest"
    [a] = sc.assertions
    assert (a.kind, a.actual, a.operator, a.expected, a.negated) == (
        "equality",
        "total([1, 2])",
        "==",
        "3",
        False,
    )
    assert sc.subjects == ["shop.cart.total"]
    assert a.evidence.span.start_line == 5
    assert a.evidence.commit == "abc123"
    assert sc.evidence.evidence_class.value == "test_specified"


def test_assert_forms():
    [sc] = extract("""
        def test_forms(x):
            assert not x.empty
            assert isinstance(x, list)
            assert 1 in x
            assert x is not None
            assert 0 < len(x) < 5
            assert x.ready
    """)
    kinds = [(a.kind, a.operator, a.negated) for a in sc.assertions]
    assert kinds == [
        ("truthiness", "truthy", True),
        ("type", "isinstance", False),
        ("membership", "in", False),
        ("identity", "is", True),
        ("comparison", "chained", False),
        ("truthiness", "truthy", False),
    ]
    assert [p.name for p in sc.preconditions] == ["x"]


def test_approx_is_classified():
    [sc] = extract("""
        import pytest
        def test_a():
            assert 0.1 + 0.2 == pytest.approx(0.3)
    """)
    assert sc.assertions[0].kind == "approx"


def test_parametrize_ids_and_values():
    scs = extract("""
        import pytest
        @pytest.mark.parametrize("a, b", [(1, 2), pytest.param(3, 4, id="big")])
        def test_add(a, b):
            assert a < b
    """)
    assert [s.param_id for s in scs] == ["1-2", "big"]
    assert [(i.name, i.value) for i in scs[1].inputs] == [("a", "3"), ("b", "4")]
    assert scs[0].id != scs[1].id
    assert scs[0].preconditions == []  # parametrized args are not fixtures


def test_explicit_ids_list():
    scs = extract("""
        import pytest
        @pytest.mark.parametrize("v", [1, 2], ids=["one", "two"])
        def test_v(v):
            assert v
    """)
    assert [s.param_id for s in scs] == ["one", "two"]


def test_stacked_parametrize_follows_pytest_order():
    scs = extract("""
        import pytest
        @pytest.mark.parametrize("x", [0, 1])
        @pytest.mark.parametrize("y", [2, 3])
        def test_foo(x, y):
            assert x != y
    """)
    # pytest: test_foo[2-0], [2-1], [3-0], [3-1]
    assert [s.param_id for s in scs] == ["2-0", "2-1", "3-0", "3-1"]


def test_dynamic_parametrize_is_reported_not_guessed():
    [sc] = extract("""
        import pytest
        CASES = [1, 2]
        @pytest.mark.parametrize("v", CASES)
        def test_v(v):
            assert v
    """)
    assert sc.param_id is None
    assert "param-dynamic" in codes(sc)


def test_raises_context_and_call_forms():
    scs = extract("""
        import pytest
        from m import f
        def test_ctx():
            with pytest.raises(ValueError, match="bad"):
                f(1)
        def test_call():
            pytest.raises(KeyError, f, 2)
    """)
    ctx, call = scs
    [x] = ctx.exceptions
    assert (x.exception, x.match, x.mechanism) == ("ValueError", '"bad"', "pytest.raises")
    assert ctx.subjects == ["m.f"]
    assert call.exceptions[0].exception == "KeyError"
    assert call.subjects == ["m.f"]


def test_unittest_methods_setup_and_mock_asserts():
    [eq, raises] = extract("""
        import unittest
        from unittest import mock
        from app import svc
        class TestSvc(unittest.TestCase):
            def setUp(self):
                self.m = mock.Mock()
            def test_eq(self):
                self.assertEqual(svc.run(1), 2)
                self.assertIsNone(svc.none())
                self.m.assert_called_once_with(1)
            def test_raises(self):
                with self.assertRaisesRegex(ValueError, "nope"):
                    svc.run(-1)
    """)
    assert eq.framework == "unittest"
    assert eq.suite == ["TestSvc"] and eq.qualname == "TestSvc::test_eq"
    assert [(a.kind, a.operator, a.expected) for a in eq.assertions] == [
        ("equality", "==", "2"),
        ("identity", "is None", "None"),
        ("call", "assert_called_once_with", "1"),
    ]
    assert [p.name for p in eq.preconditions] == ["TestSvc.setUp"]
    assert eq.subjects == ["app.svc.run", "app.svc.none"]
    [x] = raises.exceptions
    assert (x.exception, x.match, x.mechanism) == ("ValueError", '"nope"', "assertRaisesRegex")


def test_skip_xfail_and_conditional_marks():
    s1, s2, s3 = extract("""
        import pytest, sys
        @pytest.mark.skip(reason="later")
        def test_a(): assert 1
        @pytest.mark.xfail
        def test_b(): assert 1
        @pytest.mark.skipif(sys.platform == "win32", reason="posix")
        def test_c(): assert 1
    """)
    assert s1.status.skipped and s2.status.expected_failure
    assert s3.status.conditional is not None and "win32" in s3.status.conditional


def test_class_marks_and_nested_classes_inherit():
    scs = extract("""
        import pytest
        @pytest.mark.parametrize("n", [1, 2])
        class TestOuter:
            def test_a(self, n): assert n
            class TestInner:
                def test_b(self, n): assert n
    """)
    assert [(s.qualname, s.param_id) for s in scs] == [
        ("TestOuter::test_a", "1"),
        ("TestOuter::test_a", "2"),
        ("TestOuter::TestInner::test_b", "1"),
        ("TestOuter::TestInner::test_b", "2"),
    ]


def test_class_with_init_is_not_collected():
    assert (
        extract("""
        class TestNotCollected:
            def __init__(self): pass
            def test_x(self): assert 1
    """)
        == []
    )


def test_implicit_outcome_loop_nested_and_dynamic_are_reported():
    [smoke, loop] = extract("""
        def test_smoke():
            run()
        def test_loop(items):
            for i in items:
                assert i > 0
            def helper():
                assert False
            getattr(items, "x")()
    """)
    assert "implicit-outcome" in codes(smoke)
    assert {"assert-in-loop", "nested-def", "dynamic-call"} <= codes(loop)
    assert len(loop.assertions) == 1  # the nested helper's assert is not attributed


def test_property_based_tests_are_flagged():
    [sc] = extract("""
        from hypothesis import given, strategies as st
        @given(st.integers())
        def test_prop(n):
            assert n == n
    """)
    assert "property-based" in codes(sc)


def test_fixture_definitions_are_returned():
    res = PythonTestExtractor().extract(
        "tests/conftest.py",
        textwrap.dedent("""
        import pytest
        @pytest.fixture(name="client")
        def make_client():
            \"\"\"An HTTP client.\"\"\"
            return 1
    """),
        CTX,
    )
    [f] = res.fixtures
    assert (f.name, f.description) == ("client", "An HTTP client.")
    assert f.evidence is not None and f.evidence.span.start_line == 3


def test_syntax_error_is_a_diagnostic_not_a_crash():
    res = PythonTestExtractor().extract("tests/test_bad.py", "def test_x(:\n", CTX)
    assert res.scenarios == []
    assert res.diagnostics[0].code == "parse-error"


def test_stdlib_and_framework_calls_are_not_subjects():
    [sc] = extract("""
        import json, pytest
        from . import local
        def test_x():
            json.dumps({})
            local.go()
            assert True
    """)
    assert sc.subjects == [".local.go"]


def test_source_segments_match_ast_and_lines_survive_odd_separators():
    import ast

    from gitscenario.extractors import python_tests as pt

    src = (
        "def test_a():\n"
        "    s = 'caf\u00e9 \u2028 x'  # LS inside a string\n"
        "    \x0c\n"
        "    assert f(s,\n"
        "             'na\u00efve') == {\n"
        "        'k': 1}\n"
    )
    [sc] = PythonTestExtractor().extract("tests/test_x.py", src, CTX).scenarios
    [a] = sc.assertions
    tree = ast.parse(src)
    expected = ast.get_source_segment(src, tree.body[0].body[1].test.left)
    assert a.actual == expected
    assert a.evidence.span.start_line == 4
    assert a.evidence.span.snippet.startswith("    assert f(s,")
    assert pt._AST_LINE.split("a\x0cb\u2028c\r\nd") == ["a\x0cb\u2028c", "d"]
