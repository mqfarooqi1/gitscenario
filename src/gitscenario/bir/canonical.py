"""Canonical serialization, stable identifiers and content-addressed evidence."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from gitscenario.bir.models import BIR_VERSION, Atlas, EvidenceClass, EvidenceRef, SourceSpan

SNIPPET_LIMIT = 4000
"""Maximum characters of source kept per evidence span (hash covers the full text)."""


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def stable_id(prefix: str, *parts: object) -> str:
    """Deterministic identifier from structural identity. Never random, never time-based."""
    joined = "\x1f".join("" if p is None else str(p) for p in parts)
    return f"{prefix}_{sha256_text(joined)[:16]}"


def make_span(path: str, start_line: int, end_line: int, text: str) -> SourceSpan:
    truncated = len(text) > SNIPPET_LIMIT
    return SourceSpan(
        path=path,
        start_line=start_line,
        end_line=max(start_line, end_line),
        sha256=sha256_text(text),
        snippet=text[:SNIPPET_LIMIT] + ("\n…" if truncated else ""),
        truncated=truncated,
    )


def make_evidence(
    span: SourceSpan,
    method: str,
    evidence_class: EvidenceClass = EvidenceClass.TEST_SPECIFIED,
    commit: str | None = None,
) -> EvidenceRef:
    eid = stable_id("ev", evidence_class.value, method, span.path, span.start_line, span.sha256)
    return EvidenceRef(
        id=eid, evidence_class=evidence_class, method=method, span=span, commit=commit
    )


def canonical_json(data: Any) -> str:
    """Canonical JSON: sorted keys, no insignificant whitespace, UTF-8, no NaN."""
    return json.dumps(
        data, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )


def atlas_content_hash(atlas: Atlas) -> str:
    data = atlas.model_dump(mode="json")
    data.pop("content_hash", None)
    return sha256_text(canonical_json(data))


def seal(atlas: Atlas) -> Atlas:
    """Set the atlas content hash. Call after the atlas is complete."""
    atlas.content_hash = atlas_content_hash(atlas)
    return atlas


def dump_atlas(atlas: Atlas, *, pretty: bool = True) -> str:
    data = atlas.model_dump(mode="json")
    if pretty:
        return json.dumps(data, sort_keys=True, indent=2, ensure_ascii=False) + "\n"
    return canonical_json(data)


class SchemaVersionError(ValueError):
    pass


def _parse_version(v: str) -> tuple[int, int, int]:
    try:
        major, minor, patch = (int(x) for x in v.split(".")[:3])
    except ValueError as exc:
        raise SchemaVersionError(f"unparseable bir_version {v!r}") from exc
    return major, minor, patch


# Migrations map a version to a function upgrading a raw document to the next version.
# There are none yet: 0.1.0 is the first published version. Each future migration is
# registered here and covered by a test with a frozen fixture of the older version.
MIGRATIONS: dict[str, Any] = {}


def migrate(raw: dict[str, Any]) -> dict[str, Any]:
    """Upgrade a raw atlas document to the current BIR version, or refuse clearly."""
    version = str(raw.get("bir_version", ""))
    current = _parse_version(BIR_VERSION)
    found = _parse_version(version)
    if found[0] != current[0] or found > current:
        raise SchemaVersionError(
            f"atlas has bir_version {version}; this gitscenario reads {BIR_VERSION} "
            "(same major version, not newer)"
        )
    while version != BIR_VERSION:
        step = MIGRATIONS.get(version)
        if step is None:
            # Minor/patch versions are additive; documents read as-is.
            break
        raw = step(raw)
        version = str(raw["bir_version"])
    return raw


def load_atlas(text: str) -> Atlas:
    raw = json.loads(text)
    if not isinstance(raw, dict):
        raise SchemaVersionError("atlas document must be a JSON object")
    return Atlas.model_validate(migrate(raw))
