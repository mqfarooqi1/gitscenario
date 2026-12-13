"""Renderers for a behavioural review: PR comment Markdown, JSON, SARIF 2.1.0 and
GitHub workflow annotations.

All repository-derived text (test titles, file names, assertion source) is untrusted.
Markdown output neutralises HTML, @mentions, links and table syntax; annotations are
escaped so a crafted test title cannot start a second workflow command.
"""

from __future__ import annotations

import json
import re

from gitscenario import __version__
from gitscenario.bir.models import Scenario
from gitscenario.review import RULES, Finding, Review

COMMENT_MARKER = "<!-- gitscenario-review -->"
# GitHub rejects issue comments over 65 536 characters; keep a margin for the footer.
DEFAULT_MAX_CHARS = 60_000
_ICON = {"error": "🛑", "warning": "⚠️", "notice": "\N{INFORMATION SOURCE}\N{VARIATION SELECTOR-16}"}
_MD_SPECIAL = re.compile(r"([\\`*_{}\[\]()#+!|~>])")


def safe_text(text: str, limit: int = 200) -> str:
    """Untrusted text made inert for GitHub-flavoured Markdown, on one line."""
    t = " ".join(text.split())
    if len(t) > limit:
        t = t[: limit - 1] + "…"
    t = t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    t = _MD_SPECIAL.sub(r"\\\1", t)
    # '@name' pings people and '#123' links issues; an entity keeps the glyph only.
    return t.replace("@", "&#64;").replace("://", ":&#47;&#47;")


def _code(text: str, limit: int = 120) -> str:
    t = " ".join(text.split())
    if len(t) > limit:
        t = t[: limit - 1] + "…"
    fence = "``" if "`" in t else "`"
    pad = " " if t.startswith("`") or t.endswith("`") else ""
    return f"{fence}{pad}{t}{pad}{fence}"


def _where(f: Finding) -> str:
    if not f.file:
        return ""
    where = _code(f"{f.file}:{f.line}" if f.line else f.file)
    return where if f.exists_at_head else f"{where} (merge-base)"


def _verdict(rv: Review) -> str:
    c = rv.counts()
    if c["error"]:
        return f"{_ICON['error']} {c['error']} error(s), {c['warning']} warning(s)"
    if c["warning"]:
        return f"{_ICON['warning']} {c['warning']} warning(s)"
    return "✅ no behavioural regressions found in the tests"


def review_markdown(rv: Review, max_chars: int = DEFAULT_MAX_CHARS) -> str:
    cmp = rv.comparison
    s = cmp.summary()
    head = [
        COMMENT_MARKER,
        "## Behavioural review",
        "",
        f"**{_verdict(rv)}** · `{rv.merge_base[:10]}` → `{rv.head_commit[:10]}` · "
        f"{len(rv.files)} file(s) changed",
        "",
        "| Scenarios added | removed | changed | unchanged | error cases added | removed |",
        "|---|---|---|---|---|---|",
        f"| {s['added']} | {s['removed']} | {s['changed']} | {s['unchanged']} | "
        f"{s['error_handling_added']} | {s['error_handling_removed']} |",
        "",
    ]
    body: list[str] = []
    ranked = [f for f in rv.findings if f.severity != "notice"]
    notices = [f for f in rv.findings if f.severity == "notice"]
    if ranked:
        body += ["### Findings", "", "| | Rule | Where | Finding |", "|---|---|---|---|"]
        body += [_finding_row(f) for f in ranked]
        body.append("")
    if cmp.added:
        body += _details(
            f"New scenarios ({len(cmp.added)})",
            [f"- {safe_text(sc.title)} — {_code(_ident(sc))}" for sc in cmp.added],
        )
    if cmp.changed:
        lines = []
        for ch in cmp.changed:
            parts = [f"- {safe_text(ch.after.title)} — {_code(_ident(ch.after))}"]
            parts += [f"  - added assert {_code(x)}" for x in ch.added_assertions]
            parts += [f"  - removed assert {_code(x)}" for x in ch.removed_assertions]
            parts += [f"  - added raises {_code(x)}" for x in ch.added_exceptions]
            parts += [f"  - removed raises {_code(x)}" for x in ch.removed_exceptions]
            if ch.status_change:
                parts.append(f"  - status {_code(ch.status_change)}")
            lines += parts
        body += _details(f"Changed scenarios ({len(cmp.changed)})", lines)
    if rv.impacted:
        lines = []
        for path in sorted(rv.impacted):
            scs = rv.impacted[path]
            lines.append(f"- {_code(path)} — {len(scs)} scenario(s)")
            lines += [f"  - {safe_text(sc.title)} — {_code(_ident(sc))}" for sc in scs[:10]]
            if len(scs) > 10:
                lines.append(f"  - … and {len(scs) - 10} more")
        body += _details(
            f"Scenarios that exercise changed code ({len(rv.impacted)} file(s))",
            [
                "Re-read these before approving: they specify behaviour of the changed files.",
                "",
                *lines,
            ],
        )
    if notices:
        body += _details(f"Notices ({len(notices)})", [_finding_line(f) for f in notices])
    foot = [
        "",
        "<sub>Test-specified behaviour from static analysis of test source; no repository "
        "code was executed. A finding means the tests now specify something different, not "
        "that runtime behaviour changed. Subject resolution is heuristic."
        + (f" {rv.head_diagnostics} analysis limitation(s) at head." if rv.head_diagnostics else "")
        + f" gitscenario {__version__}.</sub>",
        "",
    ]
    text = "\n".join(head + body + foot)
    if len(text) <= max_chars:
        return text
    budget = max_chars - len("\n".join(head + foot)) - 200
    kept: list[str] = []
    used = 0
    for line in body:
        if used + len(line) + 1 > budget:
            break
        kept.append(line)
        used += len(line) + 1
    if kept.count("<details>") > kept.count("</details>"):
        kept.append("</details>")
    kept += ["", "_Report truncated: run `gitscenario review` locally or read the JSON output._"]
    return "\n".join(head + kept + foot)


def _ident(sc: Scenario) -> str:
    return f"{sc.file}::{sc.qualname}" + (f"[{sc.param_id}]" if sc.param_id else "")


def _finding_row(f: Finding) -> str:
    return f"| {_ICON[f.severity]} | `{f.rule}` {f.name} | {_where(f)} | {safe_text(f.message)} |"


def _finding_line(f: Finding) -> str:
    return f"- `{f.rule}` {f.name} {_where(f)} {safe_text(f.message)}"


def _details(summary: str, lines: list[str]) -> list[str]:
    return ["<details>", f"<summary>{summary}</summary>", "", *lines, "", "</details>", ""]


def review_json(rv: Review) -> str:
    def brief(sc: Scenario) -> dict[str, object]:
        return {"id": sc.id, "title": sc.title, "file": sc.file, "qualname": sc.qualname}

    data = {
        "tool": {"name": "gitscenario", "version": __version__},
        "base": {"ref": rv.base_ref, "commit": rv.base_commit},
        "head": {"ref": rv.head_ref, "commit": rv.head_commit},
        "merge_base": rv.merge_base,
        "counts": rv.counts(),
        "summary": rv.comparison.summary(),
        "findings": [
            {
                "rule": f.rule,
                "name": f.name,
                "severity": f.severity,
                "message": f.message,
                "file": f.file,
                "line": f.line,
                "scenario_id": f.scenario_id,
                "exists_at_head": f.exists_at_head,
            }
            for f in rv.findings
        ],
        "changed_files": [
            {"status": c.status, "path": c.path, "old_path": c.old_path} for c in rv.files
        ],
        "impacted": {p: [brief(s) for s in scs] for p, scs in sorted(rv.impacted.items())},
        "untested_source_changes": rv.untested,
        "evidence_class": "test_specified",
        "note": "derived from test source by static analysis; not runtime evidence",
    }
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


_SARIF_LEVEL = {"error": "error", "warning": "warning", "notice": "note"}


def review_sarif(rv: Review) -> str:
    """SARIF 2.1.0 for code scanning. Findings with no location at head are omitted,
    because code scanning requires a location in the analysed commit."""
    rules = [
        {
            "id": r.id,
            "name": r.name,
            "shortDescription": {"text": r.summary},
            "defaultConfiguration": {"level": _SARIF_LEVEL[r.severity]},
            "properties": {"tags": ["behaviour", "tests"]},
        }
        for r in RULES.values()
    ]
    index = {rid: i for i, rid in enumerate(RULES)}
    results = []
    for f in rv.findings:
        if not f.file or not f.exists_at_head:
            continue
        results.append(
            {
                "ruleId": f.rule,
                "ruleIndex": index[f.rule],
                "level": _SARIF_LEVEL[f.severity],
                "message": {"text": f.message},
                "locations": [
                    {
                        "physicalLocation": {
                            "artifactLocation": {"uri": f.file, "uriBaseId": "%SRCROOT%"},
                            "region": {"startLine": f.line or 1},
                        }
                    }
                ],
                "partialFingerprints": {
                    "gitscenarioFinding/v1": f"{f.rule}:{f.scenario_id or f.file}"
                },
            }
        )
    doc = {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "gitscenario",
                        "version": __version__,
                        "informationUri": "https://github.com/mqfarooqi1/gitscenario",
                        "rules": rules,
                    }
                },
                "automationDetails": {"id": "gitscenario/review/"},
                "versionControlProvenance": [{"revisionId": rv.head_commit}],
                "results": results,
            }
        ],
    }
    return json.dumps(doc, indent=2, ensure_ascii=False) + "\n"


def _escape_data(text: str) -> str:
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def _escape_prop(text: str) -> str:
    return _escape_data(text).replace(":", "%3A").replace(",", "%2C")


_ANNOTATION = {"error": "error", "warning": "warning", "notice": "notice"}


def review_annotations(rv: Review) -> str:
    """GitHub workflow commands, one per finding, each guaranteed to be one line."""
    lines = []
    for f in rv.findings:
        props = [f"title={_escape_prop(f'{f.rule} {f.name}')}"]
        if f.file and f.exists_at_head:
            props.insert(0, f"file={_escape_prop(f.file)}")
            if f.line:
                props.insert(1, f"line={f.line}")
        lines.append(f"::{_ANNOTATION[f.severity]} {','.join(props)}::{_escape_data(f.message)}")
    return "\n".join(lines) + ("\n" if lines else "")
