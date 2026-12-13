// Runs the in-browser scan path under Node with the same Pyodide release the site
// loads, and fails unless it finds exactly the scenarios the native scanner found.
// Usage: node web/smoke.mjs <wheel dir> <expected.json> <example dir>...
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join, relative, sep } from "node:path";
import { loadPyodide } from "pyodide";

const [wheelDir, expectedFile, ...dirs] = process.argv.slice(2);
const expected = JSON.parse(readFileSync(expectedFile, "utf8"));

const py = await loadPyodide();
await py.loadPackage(["micropip", "pydantic", "tree-sitter"]);
py.FS.mkdirTree("/wheels");
const names = readdirSync(wheelDir).filter((n) => n.endsWith(".whl"));
for (const n of names) py.FS.writeFile(`/wheels/${n}`, readFileSync(join(wheelDir, n)));
py.globals.set("wheel_names", py.toPy(names));
await py.runPythonAsync(`
import micropip
await micropip.install(["emfs:/wheels/" + n for n in wheel_names], deps=False)
`);

function walk(dir, out = []) {
  for (const n of readdirSync(dir)) {
    const p = join(dir, n);
    if (statSync(p).isDirectory()) walk(p, out);
    else out.push(p);
  }
  return out;
}

let failed = false;
for (const dir of dirs) {
  const files = {};
  for (const p of walk(dir)) files[relative(dir, p).split(sep).join("/")] = readFileSync(p, "utf8");
  py.globals.set("files", py.toPy(files));
  const got = JSON.parse(
    await py.runPythonAsync(`
import json
from gitscenario.web import Target, scan_files, wanted
out = scan_files(Target("example", "repo", None), "0" * 40, {k: v for k, v in files.items() if wanted(k)})
json.dumps(sorted(s["id"] for s in json.loads(out["atlas_json"])["scenarios"]))
`),
  );
  const want = expected[dir];
  const same = JSON.stringify(got) === JSON.stringify(want);
  console.log(`${dir}: pyodide ${got.length} scenarios, native ${want.length}, identical ids: ${same}`);
  if (!same || got.length === 0) failed = true;
}
process.exit(failed ? 1 : 0);
