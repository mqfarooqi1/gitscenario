// Scans one public GitHub repository inside this browser tab.
//
// The file list comes from the GitHub API, the test files from
// raw.githubusercontent.com at one fixed commit, and the scan runs in Pyodide with
// the same Python code the command-line tool uses. Repository files are only ever
// read as text: nothing from the repository is imported, built or run.

let config = null;
let pyodideReady = null;

const send = (msg) => self.postMessage(msg);
const step = (name, state, detail = "") => send({ type: "step", name, state, detail });

class Visible extends Error {}

function engine() {
  if (!pyodideReady) {
    pyodideReady = (async () => {
      const cdn = `https://cdn.jsdelivr.net/pyodide/v${config.pyodide}/full/`;
      const { loadPyodide } = await import(`${cdn}pyodide.mjs`);
      const py = await loadPyodide({
        indexURL: cdn,
      });
      await py.loadPackage(["micropip", "pydantic", "tree-sitter"]);
      py.globals.set("wheel_urls", py.toPy(config.wheels));
      await py.runPythonAsync(`
import micropip
await micropip.install(list(wheel_urls), deps=False)
import gitscenario.web
`);
      return py;
    })();
  }
  return pyodideReady;
}

async function github(path) {
  const res = await fetch(`https://api.github.com${path}`, {
    headers: { Accept: "application/vnd.github+json" },
  });
  if (res.ok) return res.json();
  if ((res.status === 403 || res.status === 429) && res.headers.get("x-ratelimit-remaining") === "0") {
    const reset = Number(res.headers.get("x-ratelimit-reset")) * 1000;
    const at = reset ? new Date(reset).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "later";
    throw new Visible(`GitHub's hourly limit for this network is used up. Try again after ${at}.`);
  }
  if (res.status === 404 || res.status === 422) {
    throw new Visible("GitHub has no public repository or branch by that name.");
  }
  if (res.status === 409) throw new Visible("That repository is empty.");
  throw new Visible(`GitHub answered ${res.status}. Try again in a minute.`);
}

function rawUrl(t, sha, path) {
  const enc = path.split("/").map(encodeURIComponent).join("/");
  return `https://raw.githubusercontent.com/${t.owner}/${t.repo}/${sha}/${enc}`;
}

const utf8 = new TextDecoder("utf-8", { fatal: true, ignoreBOM: true });

async function fetchAll(t, sha, paths) {
  const files = {};
  const skipped = [];
  let done = 0;
  let next = 0;
  async function lane() {
    while (next < paths.length) {
      const path = paths[next++];
      try {
        const res = await fetch(rawUrl(t, sha, path));
        if (!res.ok) throw new Error(String(res.status));
        files[path] = utf8.decode(await res.arrayBuffer());
      } catch (err) {
        skipped.push([path, err instanceof TypeError ? "could not be downloaded" : "not UTF-8 text"]);
      }
      done += 1;
      if (done % 10 === 0 || done === paths.length) step("fetch", "active", `${done} of ${paths.length}`);
    }
  }
  await Promise.all(Array.from({ length: Math.min(12, paths.length) }, lane));
  return { files, skipped };
}

async function run(input) {
  const loading = engine();
  loading.catch(() => {});

  // The target is parsed here only to address GitHub; Python parses it again and
  // its answer is the one the scan uses.
  const m = /^(?:https:\/\/github\.com\/|github\.com\/)?\/?([A-Za-z0-9][A-Za-z0-9-]{0,38})\/([A-Za-z0-9._-]{1,100}?)(?:\.git)?(?:\/tree\/([A-Za-z0-9._\/-]{1,200}))?\/?$/.exec(
    input.trim(),
  );
  if (!m || m[2].startsWith(".")) throw new Visible("Enter a public GitHub repository, such as pallets/click.");
  const t = { owner: m[1], repo: m[2], ref: m[3] || null };
  send({ type: "target", owner: t.owner, repo: t.repo, ref: t.ref });

  step("list", "active");
  const ref = t.ref ? t.ref.split("/").map(encodeURIComponent).join("/") : "HEAD";
  const commit = await github(`/repos/${t.owner}/${t.repo}/commits/${ref}`);
  const tree = await github(`/repos/${t.owner}/${t.repo}/git/trees/${commit.commit.tree.sha}?recursive=1`);
  step("list", "done", `${tree.tree.length} entries at ${commit.sha.slice(0, 7)}`);

  step("engine", "active");
  const py = await loading;
  step("engine", "done");

  py.globals.set("entries", py.toPy(tree.tree));
  py.globals.set("target_text", input);
  const sel = JSON.parse(
    await py.runPythonAsync(`
import json
from gitscenario.web import WebInputError, parse_target, select_paths
try:
    _t = parse_target(target_text)
except WebInputError as _e:
    _answer = {"error": str(_e)}
else:
    _sel = select_paths(entries)
    _answer = {"fetch": _sel.fetch, "skipped": _sel.skipped, "not_fetched": _sel.not_fetched}
json.dumps(_answer)
`),
  );
  if (sel.error) throw new Visible(sel.error.charAt(0).toUpperCase() + sel.error.slice(1) + ".");
  if (sel.fetch.length === 0) {
    step("fetch", "done", "no test files found");
  } else {
    step("fetch", "active", `0 of ${sel.fetch.length}`);
  }
  const got = sel.fetch.length ? await fetchAll(t, commit.sha, sel.fetch) : { files: {}, skipped: [] };
  if (sel.fetch.length) step("fetch", "done", `${Object.keys(got.files).length} files`);

  step("scan", "active");
  py.globals.set("files", py.toPy(got.files));
  py.globals.set("skipped", py.toPy([...sel.skipped, ...got.skipped]));
  py.globals.set("not_fetched", sel.not_fetched);
  py.globals.set("truncated", Boolean(tree.truncated));
  py.globals.set("commit_sha", commit.sha);
  const out = JSON.parse(
    await py.runPythonAsync(`
import json
from gitscenario.web import scan_files
json.dumps(scan_files(_t, commit_sha, files, [tuple(s) for s in skipped], not_fetched, truncated))
`),
  );
  step("scan", "done", `${out.summary.scenarios} scenarios`);
  send({ type: "done", commit: commit.sha, result: out });
}

self.onmessage = async (e) => {
  const msg = e.data;
  if (msg.type !== "scan") return;
  config = msg.config;
  try {
    await run(msg.repo);
  } catch (err) {
    send({
      type: "error",
      message: err instanceof Visible ? err.message : "The scan stopped unexpectedly. Reload the page to try again.",
      detail: err instanceof Visible ? "" : String(err && err.message ? err.message : err).slice(0, 500),
    });
  }
};
