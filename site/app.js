// The repository page: reads owner/repo from the address, runs the scan in a
// worker, and shows the atlas in a sandboxed frame. All text from the repository
// reaches the page through textContent or the sandboxed viewer, never as markup.

"use strict";

const config = JSON.parse(document.getElementById("config").textContent);
const base = new URL(document.baseURI);
const $ = (id) => document.getElementById(id);

function repoFromAddress() {
  const q = new URLSearchParams(location.search).get("repo");
  if (q) return q;
  let path = decodeURIComponent(location.pathname);
  if (!path.startsWith(base.pathname)) return null;
  path = path.slice(base.pathname.length).replace(/\/+$/, "");
  if (!path || path === "app.html" || path === "404.html") return null;
  return path;
}

function prettyPath(t) {
  return base.pathname + `${t.owner}/${t.repo}` + (t.ref ? `/tree/${t.ref}` : "");
}

function setStep(name, state, detail) {
  const li = $("steps").querySelector(`[data-step="${name}"]`);
  if (!li) return;
  li.dataset.state = state;
  let d = li.querySelector(".detail");
  if (!d) {
    d = document.createElement("span");
    d.className = "detail";
    li.append(d);
  }
  d.textContent = detail ? ` (${detail})` : "";
}

function download(id, name, type, text) {
  const a = $(id);
  a.href = URL.createObjectURL(new Blob([text], { type }));
  a.download = name;
}

function showResult(t, commit, out) {
  const s = out.summary;
  const rows = [
    ["Scenarios", s.scenarios],
    ["Assertions", s.assertions],
    ["Expected errors", s.expected_errors],
    ["Test files", s.test_files],
    ["Frameworks", Object.entries(s.by_framework).map(([k, v]) => `${k} ${v}`).join(", ") || "none found"],
    ["Commit", commit.slice(0, 12)],
  ];
  if (s.warnings) rows.push(["Analysis limits", `${s.warnings} (listed in the atlas)`]);
  const dl = $("tally");
  dl.replaceChildren();
  for (const [k, v] of rows) {
    const div = document.createElement("div");
    const dt = document.createElement("dt");
    const dd = document.createElement("dd");
    dt.textContent = k;
    dd.textContent = String(v);
    div.append(dt, dd);
    dl.append(div);
  }
  const stem = `${t.owner}-${t.repo}`;
  download("dl-json", `${stem}.atlas.json`, "application/json", out.atlas_json);
  download("dl-md", `${stem}.atlas.md`, "text/markdown", out.markdown);
  download("dl-html", `${stem}.atlas.html`, "text/html", out.html);
  $("on-github").href = `https://github.com/${t.owner}/${t.repo}/tree/${commit}`;
  const frame = $("viewer");
  const atlas = JSON.parse(out.atlas_json);
  const onReady = (e) => {
    if (e.source !== frame.contentWindow || !e.data || e.data.type !== "gitscenario-viewer-ready") return;
    window.removeEventListener("message", onReady);
    // The frame is sandboxed without same-origin, so its origin is opaque: "*" is the
    // only target that reaches it. The atlas is public repository data.
    frame.contentWindow.postMessage({ type: "gitscenario-atlas", atlas }, "*");
  };
  window.addEventListener("message", onReady);
  frame.src = "viewer.html";
  $("result").hidden = false;
}

function fail(message, detail) {
  const p = $("error");
  p.textContent = message;
  if (detail) p.title = detail;
  p.hidden = false;
  for (const li of $("steps").querySelectorAll('[data-state="active"]')) li.dataset.state = "failed";
}

function start(repo) {
  $("repo").value = repo.replace(/^\/+/, "");
  $("status").hidden = false;
  $("title").textContent = repo;
  const worker = new Worker("worker.js", { type: "module" });
  let target = null;
  worker.onmessage = (e) => {
    const m = e.data;
    if (m.type === "target") {
      target = m;
      const label = `${m.owner}/${m.repo}` + (m.ref ? ` @ ${m.ref}` : "");
      $("title").textContent = label;
      document.title = `${label}: GitScenario`;
      if (location.pathname !== prettyPath(m)) history.replaceState(null, "", prettyPath(m));
    } else if (m.type === "step") {
      setStep(m.name, m.state, m.detail);
    } else if (m.type === "done") {
      showResult(target, m.commit, m.result);
      worker.terminate();
    } else if (m.type === "error") {
      fail(m.message, m.detail);
      worker.terminate();
    }
  };
  worker.onerror = () => fail("The scanner could not start in this browser.");
  worker.postMessage({ type: "scan", repo, config });
}

$("host-hint").textContent = base.host + base.pathname.replace(/\/$/, "");
const repo = repoFromAddress();
if (repo) start(repo);
else $("repo").focus();
