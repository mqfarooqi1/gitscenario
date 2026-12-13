"""Assemble the deployable website from site/ and the browser wheels.

    python web/build_site.py --base /gitscenario/ --wheels wheels/ --out _site

The repository page is written twice, as app.html and as 404.html, so that GitHub
Pages answers any /<owner>/<repo> address with it. The atlas viewer is written as its
own page, viewer.html, which the repository page fills by postMessage.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PYODIDE = "314.0.8"


def build(base: str, wheels: Path, out: Path) -> None:
    if not (base.startswith("/") and base.endswith("/")):
        raise SystemExit("--base must start and end with /")
    names = sorted(p.name for p in wheels.glob("*.whl"))
    for prefix in ("gitscenario-", "tree_sitter_javascript-", "tree_sitter_typescript-"):
        if not any(n.startswith(prefix) for n in names):
            raise SystemExit(f"missing wheel {prefix}*.whl in {wheels}")
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(ROOT / "site", out, ignore=shutil.ignore_patterns("app.html"))
    (out / "wheels").mkdir()
    for n in names:
        shutil.copy2(wheels / n, out / "wheels" / n)

    # The viewer page is the CLI's self-contained viewer with no atlas embedded; the
    # repository page sends it the atlas by postMessage into a sandboxed frame.
    viewer = (ROOT / "src/gitscenario/viewer.html").read_text(encoding="utf-8")
    viewer = viewer.replace("__ATLAS_JSON__", "null").replace("__TITLE__", "GitScenario")
    (out / "viewer.html").write_text(viewer, encoding="utf-8")

    csp = "; ".join(
        [
            "default-src 'self'",
            "script-src 'self'",
            "style-src 'self' https://fonts.googleapis.com",
            "font-src https://fonts.gstatic.com",
            "img-src 'self' data:",
            "connect-src 'self'",
            "worker-src 'self'",
            "frame-src 'self'",
            "base-uri 'self'",
            "form-action 'self'",
        ]
    )
    config = {"pyodide": PYODIDE, "wheels": [f"{base}wheels/{n}" for n in names]}
    page = (ROOT / "site/app.html").read_text(encoding="utf-8")
    page = (
        page.replace("__CSP__", html.escape(csp, quote=True))
        .replace("__BASE__", html.escape(base, quote=True))
        .replace("__CONFIG__", json.dumps(config).replace("<", "\\u003c"))
    )
    if re.search(r"__[A-Z]+__", page):
        raise SystemExit("an app.html placeholder was left unfilled")
    (out / "app.html").write_text(page, encoding="utf-8")
    (out / "404.html").write_text(page, encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--wheels", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    build(a.base, a.wheels, a.out)


if __name__ == "__main__":
    main()
