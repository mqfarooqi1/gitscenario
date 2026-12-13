"""Assemble the deployable website from site/ and the browser wheels.

    python web/build_site.py --base /gitscenario/ --wheels wheels/ --out _site

The repository page is written twice, as app.html and as 404.html, so that GitHub
Pages answers any /<owner>/<repo> address with it. Its content security policy
allows the viewer's inline script and style by hash only.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import html
import json
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PYODIDE = "314.0.8"


def _hash(text: str) -> str:
    digest = base64.b64encode(hashlib.sha256(text.encode("utf-8")).digest()).decode()
    return f"'sha256-{digest}'"


def viewer_hashes() -> tuple[str, str]:
    viewer = (ROOT / "src/gitscenario/viewer.html").read_text(encoding="utf-8")
    style = re.search(r"<style>(.*?)</style>", viewer, re.S)
    script = re.search(r"<script>(.*?)</script>", viewer, re.S)
    if not style or not script:
        raise SystemExit("viewer.html no longer has one inline <style> and one <script>")
    return _hash(style.group(1)), _hash(script.group(1))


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

    style_h, script_h = viewer_hashes()
    csp = "; ".join(
        [
            "default-src 'self'",
            f"script-src 'self' {script_h}",
            f"style-src 'self' https://fonts.googleapis.com {style_h}",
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
