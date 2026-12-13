"""Measure extraction accuracy on labelled examples and scan time on real repositories.

    python benchmarks/run.py                      # labelled examples only (offline)
    python benchmarks/run.py --repo URL [--repo URL ...] [--runs 3]

Accuracy compares scenario identity (file, qualname, param id) and per-scenario counts of
assertions and expected failures against benchmarks/labels.json. Timing clones each
repository once, then times only the scan (no network) over several runs. Results are
printed as JSON; nothing is written unless --out is given.
"""

from __future__ import annotations

import argparse
import json
import platform
import statistics
import sys
import time
from pathlib import Path

from gitscenario import __version__
from gitscenario.atlas import scan
from gitscenario.ingest import clone_github, open_local, parse_github_url

HERE = Path(__file__).resolve().parent
EXAMPLES = HERE.parent / "examples"

Key = tuple[str, str, str | None]


def accuracy() -> dict[str, object]:
    labels = json.loads((HERE / "labels.json").read_text(encoding="utf-8"))
    per_repo: dict[str, object] = {}
    tp = fp = fn = count_ok = count_total = 0
    for name, rows in labels.items():
        if name.startswith("_"):
            continue
        atlas = scan(open_local(EXAMPLES / name))
        got: dict[Key, tuple[int, int]] = {}
        for s in atlas.scenarios:
            q = s.qualname if s.language == "python" else " > ".join([*s.suite, s.title])
            got[(s.file, q, s.param_id)] = (len(s.assertions), len(s.exceptions))
        want: dict[Key, tuple[int, int]] = {(f, q, p): (a, e) for f, q, p, a, e in rows}
        hit = want.keys() & got.keys()
        r_ok = sum(1 for k in hit if got[k] == want[k])
        tp += len(hit)
        fp += len(got.keys() - want.keys())
        fn += len(want.keys() - got.keys())
        count_ok += r_ok
        count_total += len(hit)
        per_repo[name] = {
            "labelled": len(want),
            "extracted": len(got),
            "matched": len(hit),
            "counts_exact": r_ok,
            "count_mismatches": sorted(
                [*k, list(want[k]), list(got[k])] for k in hit if got[k] != want[k]
            ),
            "missing": sorted(list(k) for k in want.keys() - got.keys()),
            "unexpected": sorted(list(k) for k in got.keys() - want.keys()),
        }
    return {
        "scenario_precision": round(tp / (tp + fp), 4) if tp + fp else None,
        "scenario_recall": round(tp / (tp + fn), 4) if tp + fn else None,
        "count_exact_rate": round(count_ok / count_total, 4) if count_total else None,
        "per_repo": per_repo,
    }


def timing(url: str, runs: int) -> dict[str, object]:
    t0 = time.perf_counter()
    co = clone_github(parse_github_url(url))
    clone_s = time.perf_counter() - t0
    try:
        times = []
        for _ in range(runs):
            t = time.perf_counter()
            atlas = scan(co)
            times.append(time.perf_counter() - t)
        return {
            "url": url,
            "commit": co.commit,
            "clone_s": round(clone_s, 2),
            "scan_s_median": round(statistics.median(times), 3),
            "scan_s_all": [round(x, 3) for x in times],
            "files_scanned": atlas.stats.files_scanned,
            "test_files": atlas.stats.test_files,
            "scenarios": atlas.stats.scenarios,
            "assertions": atlas.stats.assertions,
            "uncertainties": atlas.stats.uncertainties,
            "diagnostics": len(atlas.diagnostics),
        }
    finally:
        co.cleanup()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", action="append", default=[])
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    result = {
        "gitscenario": __version__,
        "python": platform.python_version(),
        "platform": platform.platform(),
        "processor": platform.processor() or platform.machine(),
        "accuracy": accuracy(),
        "timing": [timing(u, max(1, a.runs)) for u in a.repo],
    }
    text = json.dumps(result, indent=2)
    if a.out:
        a.out.write_text(text + "\n", encoding="utf-8")
    sys.stdout.write(text + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
