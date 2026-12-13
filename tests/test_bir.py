from __future__ import annotations

import json
from pathlib import Path

import pytest

from gitscenario.bir import (
    BIR_VERSION,
    Atlas,
    SourceInfo,
    canonical_json,
    dump_atlas,
    load_atlas,
    make_evidence,
    make_span,
    seal,
    stable_id,
)
from gitscenario.bir.canonical import SNIPPET_LIMIT, SchemaVersionError, sha256_text
from gitscenario.schema import json_schema

ROOT = Path(__file__).resolve().parents[1]


def test_stable_id_is_deterministic_and_structural():
    a = stable_id("sc", "python", "tests/t.py", "test_x", None)
    assert a == stable_id("sc", "python", "tests/t.py", "test_x", None)
    assert a != stable_id("sc", "python", "tests/t.py", "test_x", "p1")
    assert a.startswith("sc_") and len(a) == 3 + 16


def test_stable_id_separator_prevents_concatenation_collisions():
    assert stable_id("x", "ab", "c") != stable_id("x", "a", "bc")


def test_canonical_json_sorted_compact_and_rejects_nan():
    assert canonical_json({"b": 1, "a": [1, 2]}) == '{"a":[1,2],"b":1}'
    with pytest.raises(ValueError):
        canonical_json({"x": float("nan")})


def test_span_hash_covers_full_text_even_when_truncated():
    text = "x" * (SNIPPET_LIMIT + 50)
    span = make_span("f.py", 1, 1, text)
    assert span.truncated
    assert span.sha256 == sha256_text(text)
    assert len(span.snippet) < len(text)


def test_evidence_id_is_content_addressed():
    s1 = make_span("f.py", 3, 4, "assert a == b")
    s2 = make_span("f.py", 3, 4, "assert a == c")
    assert make_evidence(s1, "m").id == make_evidence(s1, "m").id
    assert make_evidence(s1, "m").id != make_evidence(s2, "m").id


def _atlas() -> Atlas:
    return seal(Atlas(generator="test", source=SourceInfo(kind="local", location="r")))


def test_seal_and_roundtrip_preserve_hash():
    atlas = _atlas()
    again = load_atlas(dump_atlas(atlas))
    assert again.content_hash == atlas.content_hash
    assert seal(again).content_hash == atlas.content_hash


def test_load_refuses_newer_or_other_major_versions():
    raw = json.loads(dump_atlas(_atlas()))
    major, minor, _patch = (int(x) for x in BIR_VERSION.split("."))
    raw["bir_version"] = f"{major + 1}.0.0"
    with pytest.raises(SchemaVersionError):
        load_atlas(json.dumps(raw))
    raw["bir_version"] = f"{major}.{minor + 1}.0"
    with pytest.raises(SchemaVersionError):
        load_atlas(json.dumps(raw))
    raw["bir_version"] = "garbage"
    with pytest.raises(SchemaVersionError):
        load_atlas(json.dumps(raw))


def test_unknown_fields_are_rejected():
    raw = json.loads(dump_atlas(_atlas()))
    raw["surprise"] = 1
    with pytest.raises(ValueError):
        load_atlas(json.dumps(raw))


def test_published_schema_matches_models():
    committed = ROOT / "schemas" / f"bir-{BIR_VERSION}.schema.json"
    assert committed.exists(), "run: gitscenario schema -o schemas/bir-<version>.schema.json"
    assert json.loads(committed.read_text(encoding="utf-8")) == json_schema()


def test_schema_declares_all_evidence_classes():
    classes = json_schema()["$defs"]["EvidenceClass"]["enum"]
    assert classes == [
        "observed",
        "test_specified",
        "documented",
        "statically_inferred",
        "hypothetical",
        "unknown",
    ]
